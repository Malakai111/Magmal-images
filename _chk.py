import re, sys

p = "orion.js"
s = open(p, encoding="utf-8").read()

bt = chr(96)  # backtick
positions = [m.start() for m in re.finditer(re.escape(bt), s)]
print("Total backticks:", len(positions))
for off in positions:
    ln = s.count("\n", 0, off) + 1
    print("  backtick at line", ln, "offset", off)
