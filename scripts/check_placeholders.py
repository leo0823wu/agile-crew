"""Every ${key} / getProperty('key') used in code or templates must exist in each given properties file
(or have a default / be an env var). usage: check_placeholders.py <repo> <props1> [<props2> ...]"""
import re, os, sys
repo = sys.argv[1]; props = sys.argv[2:]
used = {}
for base, _, files in os.walk(os.path.join(repo, 'src', 'main')):
    for f in files:
        if not f.endswith(('.java', '.html', '.js', '.xml')): continue
        p = os.path.join(base, f)
        s = open(p, encoding='utf-8', errors='ignore').read()
        s_nocomment = re.sub(r'^\s*//.*$', '', s, flags=re.M)
        scopes = re.findall(r'@Value\(\s*"([^"]*)"', s_nocomment) if f.endswith('.java') else []
        for sc in scopes:
          for m in re.finditer(r'\$\{([\w.\-\[\]]+)(:[^}]*)?\}', sc):
            if m.group(2) is not None: continue  # has default
            used.setdefault(m.group(1), set()).add(os.path.relpath(p, repo))
        for m in re.finditer(r"getProperty\(\s*['\"]([\w.\-]+)['\"]", s_nocomment):
            used.setdefault(m.group(1), set()).add(os.path.relpath(p, repo))
bad = 0
for pf in props:
    keys = set()
    for ln in open(os.path.join(repo, pf), encoding='utf-8', errors='ignore'):
        ln = ln.strip()
        if not ln or ln.startswith('#') or '=' not in ln: continue
        keys.add(ln.split('=', 1)[0].strip())
    missing = {k: v for k, v in used.items() if k not in keys and not k.isupper()}  # UPPER = env var
    for k, v in sorted(missing.items()):
        print(f'MISSING in {pf}: {k}  <- {sorted(v)[:3]}'); bad += 1
print(f'checked {len(used)} keys x {len(props)} files, missing={bad}')
