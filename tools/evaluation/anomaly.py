"""Controlled large synthetic observations only. Anomaly locations stay in the evaluator."""
from collections import defaultdict
from .large import (json, EXE, Source, Path, uuid4, generate, Role, Browse, LazyGeometry, read_key,
                    request_json, HTTPSConnection, ArgumentParser, dist)
from ai_cad.operators.geometry.spatial import local_spacing


def observe(pid, env, root, version):
    meta = json.loads((root/"fixture.json").read_text())
    roles = tuple(Role(str(i), f"F{i}", ("Surfaces",)) for i in range(1,257))
    src = Source(pid, EXE, "synthetic", root/meta["name"], version, roles)
    reader = LazyGeometry(src, ("Surfaces",))
    browser = Browse(reader)
    model, credential = read_key(env)
    log = root / uuid4().hex
    log.mkdir()
    print(log, flush=True)
    def ask(name, message):
        reply = request_json(HTTPSConnection("dashscope.aliyuncs.com", timeout=60),
                             "/compatible-mode/v1/chat/completions", model, [dict(role="user", content=message)], credential)
        print(str(reply)[:200], flush=True)
        (log/(name+".json")).write_text(json.dumps(dict(message=message,reply=reply)))
        return reply

    leaves = {k:v["features"] for k,v in browser.tree.items() if "features" in v}
    rows = {k:v for leaf in leaves.values() for k,v in leaf.items()}
    locations = {k:region for region,leaf in leaves.items() for k in leaf}
    groups = defaultdict(list)
    for pair, value in local_spacing(rows).items():
        groups[round(value, 4)].append(pair)
    keys = list(groups)
    summary = [dict(group=i, spacing_mm=d, pairs=len(groups[d])) for i,d in enumerate(keys)]
    choice = ask("survey", "调查曲面阵列中值得复核的间隔异常，包含不同方向的偏差。以下是全部最近质心对的间距分布，"
                 "不是实际间隙。自主选择需进一步测量的分组，不确定时可不选。返回 JSON 字段 groups 为组号数组。"+json.dumps(summary))
    ids = choice["groups"]
    if not isinstance(ids,list) or not all(type(i) is int and 0 <= i < len(keys) for i in ids):
        raise ValueError("Invalid group")
    candidates = [pair for i in ids for pair in groups[keys[i]]]
    if not 1 <= len(candidates) <= 12:
        raise ValueError("No hypothesis or scope too broad")
    details = [dict(pair=i, regions=[locations[k] for k in pair], centers_mm=[rows[k]["center_mm"] for k in pair])
               for i,pair in enumerate(candidates)]
    selected = ask("locate","请选择需要在 CATIA 中分别复测的对象对。返回 JSON 字段 pairs 为编号数组。"+json.dumps(details))["pairs"]
    if not isinstance(selected,list) or not all(type(i) is int and 0 <= i < len(candidates) for i in selected) or len(set(selected))!=len(selected):
        raise ValueError("Invalid pairs")
    observed = []
    for i in selected:
        left,right = candidates[i]
        for owner in (left,right):
            region = "R"
            browser.read(region)
            for part in locations[owner].split(".")[1:]:
                region += "."+part
                browser.read(region)
        a,b = [browser.page(k)["edges"] for k in (left,right)]
        options = [(u,v) for u in a for v in b]
        table = "边对编号 | 第一边弧长 | 第二边弧长 | 两边中点间距 (mm)\n"
        for j,(u,v) in enumerate(options):
            table += f"{j+1} | {a[u]['length_mm']:.3f} | {b[v]['length_mm']:.3f} | {dist(a[u]['middle_mm'],b[v]['middle_mm']):.3f}\n"
        attempts = []
        for attempt in range(3):
            feedback = ("实测核验失败，请查阅前次边对编号、边间距和面间距，选择其他边对。"+json.dumps([[t["pair"],round(t["result"]["minimum_mm"],4), round(t["result"]["supports"]["minimum_mm"],4)] for t in attempts])) if attempts else ""
            available = "\n".join(line for j,line in enumerate(table.splitlines())
                                  if not any(t["pair"] == j for t in attempts))
            n = ask(f"edges-{i}-{attempt}", "选择实测工具的参数，不要估算测量值。请实测两张曲面间的最小距离，并核对间隙两侧相向的整条长边之间的最近点。\n"
                    + available+"\n"+feedback+' 只返回 JSON {"pair":要测的边对编号整数}')["pair"]
            if type(n) is not int or not 1<=n<=len(options):
                raise ValueError("Unknown candidate")
            if any(t["pair"] == n for t in attempts):
                continue
            measured = browser.closest(*options[n-1])
            attempts.append(dict(pair=n, result=measured))
            if abs(measured["minimum_mm"]-measured["supports"]["minimum_mm"]) < 1e-6:
                break
        else:
            raise ValueError("No verified pair")
        evidence = browser.differential(*options[n-1],log)
        observed.append(dict(attempts=attempts,owners=[left,right],edges=options[n-1], evidence=evidence))
    src.verify()
    (log/"audit.json").write_text(json.dumps(dict(version=version,model=model,calls=reader.calls, observations=observed)))
    return observed


def verify(observed, expected):
    found = set()
    for result in observed:
        cells = {divmod(((int(s[1:])-1)*71+31)%256,16) for s in result["owners"]}
        col,row = min(cells)
        assert row%2 == 0 and cells == {(col,row),(col,row+1)}
        found.add((col,row//2))
        data = result["evidence"]["measured"]
        print((col,row//2), data["minimum_mm"], data["supports"]["minimum_mm"])
        assert abs(data["supports"]["minimum_mm"]-data["minimum_mm"]) < 1e-6
    assert found == set(expected)


if __name__=="__main__":
    parser = ArgumentParser()
    parser.add_argument("--pid", required=True,type=int)
    parser.add_argument("--qwen-env", required=True,type=Path)
    args = parser.parse_args()
    changes = {(11,2):41,(4,6):11}
    verify(observe(args.pid,args.qwen_env,*generate(args.pid,spacings=changes)),changes)
