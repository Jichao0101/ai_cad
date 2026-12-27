"""Bounded model selection. Only validated choices cross into an effectful caller."""
from ai_cad.core.journal import canonical


class Choices:
    def __init__(self, scope):
        self.scope = scope
        self.used = set()
        self.rejections = []

    def remember(self, value):
        self.used.add(canonical([self.scope,value]))

    def reserve(self, version, operation, arguments):
        """Deduplicate resolved CAD requests, independent of model annotations."""
        identity = canonical([self.scope,version,operation,arguments])
        if identity in self.used:
            raise ValueError("该版本已试过同一构造和参数，请更换对象、参数或工法")
        self.used.add(identity)

    def choose(self, ask, prompt, options, validate, attempts=3):
        # Key by resolved action, so aliases and changed option labels cannot replay it.
        used = self.used
        def key(value):
            return canonical([self.scope,value])
        available = {k:v for k,v in options.items() if key(v) not in used}
        if not available:
            raise ValueError("No untried choices")
        seen = set()
        feedback = ""
        for _ in range(attempts):
            reply = ask(prompt+" 可选项 "+canonical(available)+feedback)
            try:
                choice = reply["choice"]
                if type(choice) is int:
                    choice = str(choice)
                if type(choice) is not str or choice not in available:
                    raise ValueError("请选择当前列表中的一个有效编号")
                args = validate(available[choice],reply)
                identity = key(args)
                if identity in used:
                    raise ValueError("相同对象及参数已试算")
            except (KeyError,ValueError,TypeError) as exc:
                self.rejections.append(dict(reply=reply,error=str(exc)))
                identity = canonical(reply)
                if identity in seen:
                    break
                seen.add(identity)
                feedback = " 上次请求被拒绝 "+str(exc)+"，请修正。上次提交 "+identity
                continue
            used.add(identity)
            return args
        raise ValueError("Choice budget exhausted or invalid request repeated")
