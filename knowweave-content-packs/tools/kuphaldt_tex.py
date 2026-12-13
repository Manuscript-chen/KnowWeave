"""Convert Kuphaldt Socratic question .tex files (question/answer/notes sections)
into Markdown. Handles text, bold/italic, math ($...$, $$...$$), bullet items,
truth-table \\halign blocks (to Markdown tables) and EPS figures (referenced as
PNG files rendered beforehand)."""
import re

def _strip_comments(t: str) -> str:
    out = []
    for ln in t.split('\n'):
        # remove unescaped % comments
        m = re.search(r'(?<!\\)%', ln)
        if m:
            ln = ln[:m.start()]
        out.append(ln)
    return '\n'.join(out)

def _balanced(t: str, start: int):
    """t[start] == '{'; return (content, index_after_closing)."""
    depth = 0
    for i in range(start, len(t)):
        c = t[i]
        if c == '{' and (i == 0 or t[i-1] != '\\'):
            depth += 1
        elif c == '}' and t[i-1] != '\\':
            depth -= 1
            if depth == 0:
                return t[start+1:i], i+1
    return t[start+1:], len(t)

def _convert_halign(block: str) -> str:
    rows = []
    for m in re.finditer(r'(?m)^(.*?)\\cr\b', block):
        row = m.group(1)
        if '\\halign' in row or '\\vrule' in row and '#' in row:
            continue
        cells = [c.strip() for c in row.split('&')]
        cells = [re.sub(r'\\(strut|quad|hfil|vrule)\b', '', c).strip() for c in cells]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ''
    w = max(len(r) for r in rows)
    rows = [r + [''] * (w - len(r)) for r in rows]
    md = ['| ' + ' | '.join(rows[0]) + ' |', '|' + ' --- |' * w]
    for r in rows[1:]:
        md.append('| ' + ' | '.join(r) + ' |')
    return '\n'.join(md)

def tex_to_md(t: str, fig_prefix: str = 'figures/') -> str:
    t = t.replace('\r\n', '\n')
    # drop copyright comment lines entirely before stripping comments
    t = '\n'.join(ln for ln in t.split('\n') if not re.match(r'\s*%\s*(Copyright|This means you may)', ln))
    t = _strip_comments(t)
    # truth tables (\halign blocks), possibly wrapped in $$\vbox{...}$$
    def find_block(t):
        i = t.find('\\halign')
        if i < 0:
            return None
        st = i
        vb = t.rfind('$$\\vbox{', 0, i)
        if vb >= 0 and t[vb:i].count('\n') < 6:
            st = vb
        # find opening brace of \halign{...}
        ob = t.find('{', i)
        _, after = _balanced(t, ob)
        en = after
        # closing braces of \vbox and $$
        rest = t[en:]
        m = re.match(r'\s*\}?\s*\$\$', rest)
        if vb >= 0 and m:
            en += m.end()
        elif vb >= 0:
            m2 = re.match(r'\s*\}', rest)
            if m2:
                en += m2.end()
            m3 = re.match(r'\s*\$\$', t[en:])
            if m3:
                en += m3.end()
        return st, en
    guard = 0
    while guard < 50:
        guard += 1
        blk = find_block(t)
        if not blk:
            break
        st, en = blk
        t = t[:st] + '\n\n' + _convert_halign(t[st:en]) + '\n\n' + t[en:]
    # figures
    t = re.sub(r'\\epsfbox\{([^}]*)\}', lambda m: '\n\n![figure](' + fig_prefix + m.group(1).rsplit('.', 1)[0] + '.png)\n\n', t)
    # font switches inside groups {\it x} {\bf x} {\tt x}
    for _ in range(4):
        t = re.sub(r'\{\\(it|em)\s+([^{}]*)\}', r'*\2*', t)
        t = re.sub(r'\{\\bf\s+([^{}]*)\}', r'**\1**', t)
        t = re.sub(r'\{\\tt\s+([^{}]*)\}', r'`\1`', t)
    # centerline
    def cl(m):
        return m.group(1)
    while True:
        m = re.search(r'\\centerline\{', t)
        if not m:
            break
        content, end = _balanced(t, m.end()-1)
        content = re.sub(r'\\bf\s*', '', content)
        t = t[:m.start()] + '**' + content.strip() + '**' + t[end:]
    # bullets
    t = re.sub(r'\\item\{\$\\bullet\$\}\s*', '\n- ', t)
    t = re.sub(r'\\item\b\s*', '\n- ', t)
    # spacing commands
    t = re.sub(r'\\(vskip|hskip)\s*[-\d.]+\s*(pt|in|cm|mm)?', '\n', t)
    t = re.sub(r'\\(medskip|smallskip|bigskip|noindent|goodbreak|par)\b', '\n', t)
    t = re.sub(r'\\underbar\{file \d+\}', '', t)
    t = re.sub(r'\\qquad\b', '    ', t)
    t = re.sub(r'\\quad\b', '  ', t)
    t = t.replace('``', '"').replace("''", '"').replace('~', ' ')
    t = re.sub(r'\\ ', ' ', t)
    # collapse blank lines
    t = re.sub(r'\n[ \t]+\n', '\n\n', t)
    t = re.sub(r'\$\$\s*\$\$', '', t)
    t = re.sub(r'\n{3,}', '\n\n', t)
    t = re.sub(r'\{\\narrower\b', '', t)
    t = re.sub(r'\\baselineskip\s*=?\s*[-\d.]+\s*(pt|in|cm|mm)?', '', t)
    t = re.sub(r'(?m)^\s*\}\s*$', '', t)
    return t.strip()

def split_sections(src: str):
    res = {}
    for name in ('QUESTION', 'ANSWER', 'NOTES'):
        m = re.search(r'%\(\s*BEGIN_' + name + r'\s*\)(.*?)%\(\s*END_' + name + r'\s*\)', src, re.S)
        res[name.lower()] = m.group(1) if m else ''
    return res

def index_tags(src: str):
    return [x.strip() for x in re.findall(r'%INDEX%\s*(.*)', src) if x.strip()]
