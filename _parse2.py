import re, esprima

s = open("orion.js", encoding="utf-8").read()
bt = chr(96)
f = s.index(bt); sc = s.index(bt, f+1)
raw = s[f+1:sc]
lines = raw.split("\n")

print("||= :", raw.count("||="), " &&= :", raw.count("&&="), " ??= :", raw.count("??="))
print("BigInt literals (\\d+n):", len(re.findall(r'(?<![0-9a-zA-Z_])\d+n\b', raw)))
print("catch { (optional catch):", len(re.findall(r'\bcatch\s*\{', raw)))

norm = raw
norm = norm.replace("??", "||")          # nullish coalescing
norm = norm.replace("&&=", "&&")        # logical assignment (crude)
norm = norm.replace("||=", "||")
norm = norm.replace("?(", "(")          # optional call (defensive)
norm = norm.replace("?.(", "(")
norm = norm.replace("?.[", "[")
norm = norm.replace("?.", ".")          # optional member access
norm = re.sub(r'\bcatch\s*\{', 'catch(_){', norm)  # optional catch binding

try:
    esprima.parseScript(norm, options={'tolerant': False})
    print("PARSE (fully normalized): VALID -> no genuine syntax errors; remaining only modern-operator artifacts esprima lacks.")
except Exception as e:
    print("PARSE ERROR:")
    print("  ", type(e).__name__, str(e)[:500])
    if hasattr(e, "lineNumber"):
        print("  line", e.lineNumber, "col", e.column)
        ln = e.lineNumber
        if 0 <= ln-1 < len(lines):
            print("  content:", lines[ln-1][:140])
