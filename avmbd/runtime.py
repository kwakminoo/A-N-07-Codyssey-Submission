import json
import math
import re

OPS = {"==", "!=", "<", "<=", ">", ">=", "all", "any", "not", "+", "-", "abs", "consecutive", "age_ms"}
VARIABLE = re.compile(r"^(?:state|t_ms|(?:payload|memory)(?:\.[A-Za-z_]\w*)+|previous(?:\.[A-Za-z_]\w*){2,})$")


def decode(value):
    """@trace SRS-MODEL"""
    try:
        return json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError) as exc:
        raise ValueError("guard/action must contain JSON, not executable code") from exc


def validate_expr(value, counters=None):
    """@trace SRS-MODEL"""
    counters = {} if counters is None else counters
    if value is None or type(value) in {bool, int, str}:
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("finite numeric expression required")
        return
    if not isinstance(value, dict):
        raise ValueError("literal or JSON expression required")
    if set(value) == {"var"}:
        if not isinstance(value["var"], str) or not VARIABLE.fullmatch(value["var"]):
            raise ValueError("unknown expression variable")
        return
    op = value.get("op")
    if op not in OPS:
        raise ValueError("unsupported expression operator")
    if op == "consecutive":
        if set(value) != {"op", "key", "message_id", "condition", "count"} or not isinstance(value["key"], str) or not value["key"] or not isinstance(value["message_id"], str) or not value["message_id"] or type(value["count"]) is not int or value["count"] <= 0:
            raise ValueError("invalid consecutive expression")
        signature = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
        if value["key"] in counters and counters[value["key"]] != signature:
            raise ValueError("counter key reused for different expressions")
        counters[value["key"]] = signature
        validate_expr(value["condition"], counters)
    elif op == "age_ms":
        if set(value) != {"op", "message_id"} or not isinstance(value["message_id"], str) or not value["message_id"]:
            raise ValueError("invalid age_ms expression")
    else:
        args = value.get("args")
        arity = 1 if op in {"not", "abs"} else 2 if op not in {"all", "any"} else None
        if set(value) != {"op", "args"} or not isinstance(args, list) or (arity is not None and len(args) != arity):
            raise ValueError("invalid expression arguments")
        for arg in args:
            validate_expr(arg, counters)


def validate_payload(value, counters):
    """@trace SRS-MODEL"""
    if isinstance(value, dict) and ("var" in value or "op" in value):
        validate_expr(value, counters)
    elif isinstance(value, dict):
        for child in value.values():
            validate_payload(child, counters)
    elif isinstance(value, list):
        for child in value:
            validate_payload(child, counters)
    else:
        validate_expr(value, counters)


def validate_guard(value, counters):
    """@trace SRS-MODEL"""
    guard = decode(value)
    if type(guard) is not bool and (not isinstance(guard, dict) or ("var" not in guard and guard.get("op") not in {"==", "!=", "<", "<=", ">", ">=", "all", "any", "not", "consecutive"})):
        raise ValueError("guard must be a boolean expression")
    validate_expr(guard, counters)


def validate_actions(actions, counters):
    """@trace SRS-MODEL"""
    value = decode(actions)
    if not isinstance(value, list):
        raise ValueError("action must be a JSON list")
    for action in value:
        if not isinstance(action, dict):
            raise ValueError("action object required")
        if set(action) == {"emit", "payload"} and isinstance(action["emit"], str) and action["emit"] and isinstance(action["payload"], dict):
            validate_payload(action["payload"], counters)
        elif set(action) == {"set", "value"} and isinstance(action["set"], str) and re.fullmatch(r"[A-Za-z_]\w*", action["set"]):
            validate_expr(action["value"], counters)
        else:
            raise ValueError("unknown model action")


def validate_model(model):
    """@trace SRS-MODEL"""
    if not isinstance(model, dict) or not isinstance(model.get("states"), list) or not isinstance(model.get("transitions"), list):
        raise ValueError("state model object required")
    states = [row.get("id") for row in model["states"] if isinstance(row, dict)]
    if len(states) != len(model["states"]) or not all(isinstance(s, str) and s for s in states) or len(set(states)) != len(states) or model.get("initial_state") not in states:
        raise ValueError("unique states and a valid initial state required")
    counters, identities = {}, set()
    for row in model["transitions"]:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"] or row["id"] in identities or row.get("from") not in states or row.get("to") not in states or not isinstance(row.get("event"), str) or not row["event"]:
            raise ValueError("invalid transition identity or state reference")
        identities.add(row["id"])
        if not isinstance(row.get("req_ids"), list) or not row["req_ids"] or any(not isinstance(r, str) or not r for r in row["req_ids"]):
            raise ValueError("transition requirement IDs required")
        validate_guard(row["guard"], counters)
        validate_actions(row["action"], counters)
    if not isinstance(model.get("initial_memory", {}), dict) or not isinstance(model.get("rules", []), list) or not isinstance(model.get("state_entry_actions", {}), dict):
        raise ValueError("invalid auxiliary model collections")
    validate_payload(model.get("initial_memory", {}), counters)
    for row in model.get("rules", []):
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not isinstance(row.get("event"), str) or type(row.get("period_ms", 0)) is not int or row.get("period_ms", 0) < 0:
            raise ValueError("invalid auxiliary rule")
        validate_guard(row["guard"], counters)
        validate_actions(row["action"], counters)
    for state, actions in model.get("state_entry_actions", {}).items():
        if state not in states:
            raise ValueError("entry actions reference an unknown state")
        validate_actions(actions, counters)
    return model


class FsmBase:
    def __init__(self, model):
        """@trace SRS-MODEL"""
        self.model = json.loads(json.dumps(validate_model(model), allow_nan=False))
        self.state = self.model["initial_state"]
        self.memory = json.loads(json.dumps(self.model.get("initial_memory", {})))
        self.latest, self.previous, self.counters, self.rule_times = {}, {}, {}, {}
        self.last_transition_id = None
        self.last_time = None
        self.start_time = None
        self.counter_cache = {}

    def _var(self, name, msg):
        """@trace SRS-MODEL"""
        values = {"state": self.state, "t_ms": msg["t_ms"], "payload": msg["payload"], "memory": self.memory, "previous": self.previous}
        value = values
        for part in name.split("."):
            if not isinstance(value, dict) or part not in value:
                return None
            value = value[part]
        return value

    def _expr(self, value, msg):
        """@trace SRS-MODEL"""
        if not isinstance(value, dict):
            return value
        if "var" in value:
            return self._var(value["var"], msg)
        op = value["op"]
        if op == "age_ms":
            seen = self.latest.get(value["message_id"])
            return msg["t_ms"] - (seen["t_ms"] if seen else self.start_time)
        if op == "consecutive":
            key = value["key"]
            if key not in self.counter_cache:
                if msg["message_id"] == value["message_id"]:
                    self.counters[key] = self.counters.get(key, 0) + 1 if self._expr(value["condition"], msg) else 0
                    self.counter_cache[key] = self.counters[key] >= value["count"]
                else:
                    self.counter_cache[key] = False
            return self.counter_cache[key]
        args = [self._expr(arg, msg) for arg in value["args"]]
        if op == "all":
            return all(args)
        if op == "any":
            return any(args)
        if op == "not":
            return not args[0]
        if op == "abs":
            return abs(args[0]) if args[0] is not None else None
        left, right = args
        if op == "==":
            return left == right
        if op == "!=":
            return left != right
        if left is None or right is None:
            return False if op in {"<", "<=", ">", ">="} else None
        if op == "<":
            return left < right
        if op == "<=":
            return left <= right
        if op == ">":
            return left > right
        if op == ">=":
            return left >= right
        if op == "+":
            return left + right
        return left - right

    def _payload(self, value, msg):
        """@trace SRS-MODEL"""
        if isinstance(value, dict) and ("var" in value or "op" in value):
            return self._expr(value, msg)
        if isinstance(value, dict):
            return {key: self._payload(child, msg) for key, child in value.items()}
        if isinstance(value, list):
            return [self._payload(child, msg) for child in value]
        return value

    def _actions(self, actions, msg):
        """@trace SRS-MODEL"""
        emitted = []
        for action in decode(actions):
            if "emit" in action:
                emitted.append({"message_id": action["emit"], "payload": self._payload(action["payload"], msg)})
            else:
                self.memory[action["set"]] = self._expr(action["value"], msg)
        return emitted

    def step(self, msg):
        """@trace SRS-MODEL"""
        if not isinstance(msg, dict) or type(msg.get("t_ms")) is not int or msg["t_ms"] < 0 or not isinstance(msg.get("message_id"), str) or not msg["message_id"] or not isinstance(msg.get("payload"), dict):
            raise ValueError("message requires integer t_ms, message_id and payload object")
        if self.last_time is not None and msg["t_ms"] < self.last_time:
            raise ValueError("messages must be in timestamp order")
        json.dumps(msg, allow_nan=False)
        self.last_time = msg["t_ms"]
        if self.start_time is None:
            self.start_time = msg["t_ms"]
        self.previous = {kind: item["payload"] for kind, item in self.latest.items()}
        self.latest[msg["message_id"]] = json.loads(json.dumps(msg))
        self.last_transition_id = None
        self.counter_cache = {}
        emitted = []
        for rule in self.model.get("rules", []):
            period = rule.get("period_ms", 0)
            due = not period or msg["t_ms"] - self.rule_times.get(rule["id"], self.start_time) >= period
            if rule["event"] in {"ANY", msg["message_id"]} and due and self._expr(decode(rule["guard"]), msg) is True:
                emitted.extend(self._actions(rule["action"], msg))
                self.rule_times[rule["id"]] = msg["t_ms"]
        for transition in self.model["transitions"]:
            if transition["from"] == self.state and transition["event"] in {"ANY", msg["message_id"]} and self._expr(decode(transition["guard"]), msg) is True:
                emitted.extend(self._actions(transition["action"], msg))
                changed = self.state != transition["to"]
                self.state = transition["to"]
                self.last_transition_id = transition["id"]
                if changed:
                    self.counters = {}
                    self.counter_cache = {}
                    emitted.extend(self._actions(self.model.get("state_entry_actions", {}).get(self.state, []), msg))
                break
        return emitted
