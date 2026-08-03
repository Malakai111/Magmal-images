import re

p = "orion.js"
s = open(p, encoding="utf-8").read()

bt = chr(96)
first = s.index(bt)
second = s.index(bt, first + 1)
raw = s[first + 1:second]

# Show content lines around esprima's complaint (content line 135)
raw_lines = raw.split("\n")
print("=== content line 135 and around ===")
for i in range(130, 141):
    if 0 <= i-1 < len(raw_lines):
        print(f"{i}: {raw_lines[i-1][:120]}")

# Find FIRST occurrence of ?? or ?. in raw to see what esprima hit
for m in re.finditer(r"\??\?[.]", raw):  # matches ?. or ??
    ln = raw.count("\n", 0, m.start()) + 1
    print("first ?. / ?? at content line", ln, ":", raw_lines[ln-1][:80] if ln-1 < len(raw_lines) else "")
    break

# ---- String-aware bracket balancer ----
def scan(text):
    n = len(text)
    i = 0
    line = 1
    col = 1
    stack = []  # (char, line, col)
    issues = []
    opens = "([{"
    closes = ")]}"
    pairs = {")": "(", "]": "[", "}": "{"}
    state = "code"
    template_depth = 0  # nested template literals via ${...}

    def adv(ch):
        nonlocal i, line, col
        if ch == "\n":
            line += 1; col = 1
        else:
            col += 1
        i += 1

    while i < n:
        ch = text[i]

        if state == "code":
            if ch == "\n":
                line += 1; col = 1; i += 1; continue
            if ch == "/" and i+1 < n:
                nxt = text[i+1]
                if nxt == "/":
                    state = "line_comment"; i += 2; col += 2; continue
                if nxt == "*":
                    state = "block_comment"; i += 2; col += 2; continue
                # could be regex: detect by context (we are permissive; treat as regex)
                # We'll scan a regex literal
                state = "regex"; i += 1; col += 1; continue
            if ch == chr(39) or ch == '"':
                state = ("squote" if ch == chr(39) else "dquote"); i += 1; col += 1; continue
            if ch == bt:
                state = "template"; template_depth = 0; i += 1; col += 1; continue
            if ch in opens:
                stack.append((ch, line, col)); i += 1; col += 1; continue
            if ch in closes:
                if not stack:
                    issues.append(f"unmatched '{ch}' at {line}:{col}")
                else:
                    o, ol, oc = stack.pop()
                    if o != pairs[ch]:
                        issues.append(f"mismatched '{o}' (opened {ol}:{oc}) closed by '{ch}' at {line}:{col}")
                i += 1; col += 1; continue
            i += 1; col += 1; continue

        elif state == "squote":
            if ch == "\\":
                i += 2; col += 2; continue
            if ch == chr(39):
                state = "code"; i += 1; col += 1; continue
            if ch == "\n":
                issues.append(f"unterminated string at {line}"); state = "code"
            i += 1; col += 1; continue

        elif state == "dquote":
            if ch == "\\":
                i += 2; col += 2; continue
            if ch == '"':
                state = "code"; i += 1; col += 1; continue
            if ch == "\n":
                issues.append(f"unterminated string at {line}"); state = "code"
            i += 1; col += 1; continue

        elif state == "template":
            if ch == "\\":
                i += 2; col += 2; continue
            if ch == bt:
                if template_depth > 0:
                    # this closes a ${...} interpolated template? No: ${ opens, } closes, but nested templates use ${
                    # Actually a backtick inside ${} ... handled below.
                    pass
                i += 1; col += 1; # stay in template
                # if no pending ${, closing backtick ends template
                if template_depth == 0:
                    state = "code"
                continue
            if ch == "$" and i+1 < n and text[i+1] == "{":
                state = "template_expr"; i += 2; col += 2; continue
            if ch == "\n":
                line += 1; col = 1; i += 1; continue
            i += 1; col += 1; continue

        elif state == "template_expr":
            # Inside ${...} inside a template literal. Track () [] {} and nested template/string
            template_depth += 1
            state = "code_template"
            # fall through handling below by continuing
            # We handle by going to a template-aware code state
            # Use separate handling:
            state = "code_template"
            continue

        elif state == "code_template":
            # like code but } returns to template
            if ch == "\n":
                line += 1; col = 1; i += 1; continue
            if ch == "/" and i+1 < n and text[i+1] == "/":
                state = "line_comment"; i += 2; col += 2; continue
            if ch == "/" and i+1 < n and text[i+1] == "*":
                state = "block_comment"; i += 2; col += 2; continue
            if ch == chr(39) or ch == '"':
                state = ("tpl_squote" if ch == chr(39) else "tpl_dquote"); i += 1; col += 1; continue
            if ch == bt:
                # nested template literal inside ${}
                state = "template"; i += 1; col += 1; continue
            if ch in opens:
                stack.append((ch, line, col, True)); i += 1; col += 1; continue
            if ch in closes:
                if ch == "}" and template_depth > 0 and (not stack or stack[-1][0] != "{"):
                    # could be template_depth closing? handle below
                    pass
                if not stack:
                    issues.append(f"unmatched '{ch}' at {line}:{col}")
                else:
                    top = stack.pop()
                    o = top[0]
                    if o != pairs[ch]:
                        issues.append(f"mismatched '{o}' closed by '{ch}' at {line}:{col}")
                    if ch == "}":
                        template_depth -= 1
                        if template_depth == 0:
                            state = "template"
                i += 1; col += 1; continue
            i += 1; col += 1; continue

        elif state == "tpl_squote":
            if ch == "\\": i += 2; col += 2; continue
            if ch == chr(39): state = "code_template"; i += 1; col += 1; continue
            if ch == "\n": issues.append(f"unterminated string at {line}"); state = "code_template"
            i += 1; col += 1; continue

        elif state == "tpl_dquote":
            if ch == "\\": i += 2; col += 2; continue
            if ch == '"': state = "code_template"; i += 1; col += 1; continue
            if ch == "\n": issues.append(f"unterminated string at {line}"); state = "code_template"
            i += 1; col += 1; continue

        elif state == "line_comment":
            if ch == "\n": state = "code"; line += 1; col = 1; i += 1; continue
            i += 1; col += 1; continue

        elif state == "block_comment":
            if ch == "*" and i+1 < n and text[i+1] == "/":
                i += 2; col += 2; state = "code"; continue
            if ch == "\n": line += 1; col = 1; i += 1; continue
            i += 1; col += 1; continue

        elif state == "regex":
            # crude regex scan until unescaped /
            if ch == "\\":
                i += 2; col += 2; continue
            if ch == "/":
                state = "code"; i += 1; col += 1; continue
            if ch == "\n":
                issues.append(f"unterminated regex at {line}"); state = "code"
            i += 1; col += 1; continue

    if stack:
        for o, ol, oc, *rest in stack:
            issues.append(f"unclosed '{o}' opened at {ol}:{oc}")
    return issues

# Check OUTER file and the extracted ORION_SCRIPT content
print("\n=== Bracket scan of ORION_SCRIPT content ===")
iss = scan(raw)
print("issues:", len(iss))
for x in iss[:30]:
    print(" ", x)

print("\n=== Bracket scan of OUTER file ===")
iss2 = scan(s)
print("issues:", len(iss2))
for x in iss2[:30]:
    print(" ", x)
