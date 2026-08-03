import re
import esprima

p = "orion.js"
s = open(p, encoding="utf-8").read()

bt = chr(96)
first = s.index(bt)
second = s.index(bt, first + 1)
raw = s[first + 1:second]
print("template literal length:", len(raw))

# Check for template interpolation ${...} which the outer literal would interpret
interp = [m.start() for m in re.finditer(r"\$\{", raw)]
print("Number of ${ interpolations inside template literal:", len(interp))
if interp:
    for pos in interp[:10]:
        ln = raw.count("\n", 0, pos) + 1
        print("  ${ at line", ln)

# Now parse the extracted content as JS (mode='script' is fine; new Function wraps as function body)
# new Function(body) treats body as function body (statements). Use esprima.parseScript.
try:
    esprima.parseScript(raw, options={'tolerant': False})
    print("PARSE: ORION_SCRIPT content is syntactically VALID")
except Exception as e:
    print("PARSE ERROR in ORION_SCRIPT content:")
    print("  type:", type(e).__name__)
    print("  message:", str(e)[:500])
    # Try to find line
    if hasattr(e, "lineNumber"):
        print("  line:", e.lineNumber, "col:", e.column)

# Also parse the WHOLE file (the outer userscript)
try:
    esprima.parseModule(s, options={'tolerant': False})
    print("PARSE: outer file is VALID as a module")
except Exception as e:
    try:
        esprima.parseScript(s, options={'tolerant': False})
        print("PARSE: outer file is VALID as a script")
    except Exception as e2:
        print("PARSE ERROR in outer file:")
        print("  message:", str(e2)[:500])
        if hasattr(e2, "lineNumber"):
            print("  line:", e2.lineNumber, "col:", e2.column)
