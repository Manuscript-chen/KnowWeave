import sys, json, re, os, shutil
sys.path.insert(0, os.path.dirname(__file__))
from kuphaldt_tex import *

PACKS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get('KW_PACKS_WORK', os.path.join(os.path.dirname(PACKS_ROOT), 'kw-packs-work'))
OUT = os.path.join(PACKS_ROOT, 'quiz', 'digital-classic-kuphaldt')
SRC = f'{WORK}/kup_src/selec/src'
topics = json.load(open(f'{WORK}/kup_topics.json'))

WS_ZH = {'binary': '二进制与数制', 'boolean': '布尔代数', 'counters': '计数器', 'flipflop': '触发器与锁存器', 'gates': '逻辑门与真值表'}
DIFF = {'binary': 0.3, 'gates': 0.3, 'boolean': 0.5, 'flipflop': 0.55, 'counters': 0.6}
SOURCE = 'Kuphaldt《Socratic Electronics》数字电路练习（Tony R. Kuphaldt，CC BY 1.0）'
SOURCE_URL = 'https://www.ibiblio.org/kuphaldt/socratic/socratic.html'

def clean(md):
    md = re.sub(r'\$\$\s*(!\[[^\]]*\]\([^)]*\))\s*\$\$', r'\1', md)
    md = re.sub(r'\\underbar\{[^}]*\}', '', md)
    md = re.sub(r'[ \t]+\n', '\n', md)
    md = re.sub(r'\n{3,}', '\n\n', md)
    return md.strip()

qs = []
used_figs = set()
for fid in sorted(topics):
    if fid == '00805':
        continue
    raw = open(f'{SRC}/{fid}.tex', encoding='latin-1').read()
    sec = split_sections(raw)
    q = clean(tex_to_md(sec['question']))
    a = clean(tex_to_md(sec['answer']))
    n = clean(tex_to_md(sec['notes']))
    tags = index_tags(raw)
    ws = [w for w in topics[fid] if w != 'intro']
    for part in (q, a, n):
        for f in re.findall(r'!\[[^\]]*\]\(figures/([^)]+)\)', part):
            used_figs.add(f)
    expl = a
    if n:
        expl = (a + '\n\n【教师备注】' + n).strip()
    concepts = ['数字电路'] + [WS_ZH[w] for w in ws if w in WS_ZH]
    for tg in tags[:3]:
        if tg not in concepts:
            concepts.append(tg)
    diff = min(DIFF.get(w, 0.5) for w in ws) if ws else 0.5
    qs.append({
        'id': f'kup-{fid}',
        'stem': f'【Kuphaldt 经典题 file {fid}】\n\n' + q,
        'qtype': 'short',
        'options': [],
        'answer': a,
        'explanation': expl,
        'concepts': concepts,
        'difficulty': diff,
        'source': SOURCE,
        'source_url': SOURCE_URL,
        'license': 'CC BY 1.0',
        'worksheet': ws,
        'origin': 'imported',
    })

os.makedirs(f'{OUT}/figures', exist_ok=True)
missing = []
for f in sorted(used_figs):
    p = f'{WORK}/kup_png/{f}'
    if os.path.exists(p):
        shutil.copy(p, f'{OUT}/figures/{f}')
    else:
        missing.append(f)

json.dump({'questions': qs}, open(f'{OUT}/questions.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

with open(f'{OUT}/questions.md', 'w', encoding='utf-8') as fh:
    fh.write(f'# 数电经典题型：Kuphaldt Socratic 数字电路练习（{len(qs)} 题，英文原题，带答案与备注）\n\n')
    fh.write(f'> 来源：{SOURCE}，{SOURCE_URL}。CC BY 1.0：可复制、修改、再分发（含商用），需署名。\n')
    fh.write('> 题型覆盖：数制转换、逻辑门与真值表、布尔代数化简与德摩根定律、与非/或非万能门、传输延迟、锁存器与触发器（S-R/D/J-K）、时序图、同步/异步计数器、计数器级联、约翰逊计数器。\n')
    fh.write('> 原题为开放式问答题（qtype=short），答案多为填好的真值表、时序图或文字说明；配图在 figures/（由原 EPS 渲染为 PNG）。\n\n')
    for x in qs:
        fh.write(f"## {x['id']}（{' / '.join(WS_ZH[w] for w in x['worksheet'] if w in WS_ZH)}）\n\n")
        fh.write(x['stem'].split('\n\n', 1)[1] + '\n\n')
        fh.write('答案：' + x['answer'].replace('\n', '\n') + '\n')
        notes = x['explanation'][len(x['answer']):].strip()
        if notes:
            fh.write('解析：' + notes.replace('【教师备注】', '') + '\n')
        fh.write('知识点：' + ', '.join(x['concepts']) + '\n\n')
print(len(qs), 'questions;', len(used_figs), 'figs used;', 'missing', missing)
