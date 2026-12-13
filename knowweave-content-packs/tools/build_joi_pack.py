import re, glob, os, json, shutil
PACKS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.environ.get('KW_PACKS_WORK', os.path.join(os.path.dirname(PACKS_ROOT), 'kw-packs-work'))
ROOT = f'{WORK}/joi/joi-md-main'
OUT = os.path.join(PACKS_ROOT, 'quiz', 'competition-joi-preliminary')
titles = json.load(open(f'{WORK}/joi_titles.json'))
SOURCE = 'JOI（日本情報オリンピック）予選 問題文 — joi-md（CC BY-SA 4.0）'
REPO = 'https://github.com/joi-md/joi-md'

LETTER_DIFF = {'a': 0.3, 'b': 0.4, 'c': 0.55, 'd': 0.65, 'e': 0.8, 'f': 0.9}
GROUP_ADJ = {'yo1a': -0.05, 'yo1b': 0.0, 'yo1c': 0.1}
GROUP_ZH = {'yo1a': '第1回予選 A日程', 'yo1b': '第1回予選 B日程', 'yo1c': '第1回予選 C日程'}

os.makedirs(f'{OUT}/figures', exist_ok=True)
qs = []
fig_used = set()
for f in sorted(glob.glob(ROOT + '/*-yo*/*.md')):
    rel = os.path.relpath(f, ROOT)[:-3]
    contest, letter = rel.split('/')
    year = contest[:4]
    group = contest[5:]
    t = open(f, encoding='utf-8').read().replace('\r', '')
    meta = titles[rel]
    score = meta['score'] or '100'
    t = t.replace('${score}', score)
    def img(m):
        u = m.group(2).strip('"')
        name = u.replace('https://', '').replace('http://', '').replace('/', '_')
        src = f'{WORK}/joi_img/{name}'
        if os.path.exists(src):
            shutil.copy(src, f'{OUT}/figures/{name}')
            fig_used.add(name)
            return f'![{m.group(1)}](figures/{name})'
        return m.group(0)
    t = re.sub(r'!\[([^\]]*)\]\(([^)]*)\)', img, t)
    # downgrade inner headings so KnowWeave's '## ' splitter never splits a problem
    t = re.sub(r'(?m)^#{2,6}\s+', '#### ', t)
    t = t.strip()
    title = meta['title']
    # e.g. "A - 立方体 (Cube)" -> keep
    m = re.match(r'^([A-F]) - (.*)$', title)
    name = m.group(2) if m else title
    grp_zh = GROUP_ZH.get(group, '予選')
    diff = LETTER_DIFF.get(letter, 0.5) + GROUP_ADJ.get(group, 0.0)
    diff = round(min(max(diff, 0.1), 0.95), 2)
    stem = f'【JOI {year} {grp_zh} {letter.upper()}：{name}】\n\n' + t
    qs.append({
        'id': f'joi-{rel.replace("/", "-")}',
        'stem': stem,
        'qtype': 'short',
        'options': [],
        'answer': '（プログラミング問題：正解はプログラムの出力で判定。上の入力例・出力例を参照し、AtCoder の JOI コンテストで提出して採点できる）',
        'explanation': '',
        'concepts': ['プログラミング', 'アルゴリズム', '競技プログラミング', 'JOI 予選'],
        'difficulty': diff,
        'source': SOURCE,
        'source_url': meta['url'],
        'license': 'CC BY-SA 4.0',
        'language': 'ja',
        'origin': 'imported',
        'year': int(year),
        'contest': contest,
    })

json.dump({'questions': qs}, open(f'{OUT}/questions.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
with open(f'{OUT}/questions.md', 'w', encoding='utf-8') as fh:
    fh.write(f'# 竞赛题：JOI 日本信息学奥赛 预选赛编程题（{len(qs)} 题，日文原题）\n\n')
    fh.write('> 来源：JOI 公式题面 Markdown 仓库 joi-md，许可证 CC BY-SA 4.0（JOI 自 2005/2006 年度起的过去问题及图表均按 CC BY-SA 4.0 提供：https://www2.ioi-jp.org/joi/task_license.html）。\n')
    fh.write('> 使用条件：署名（JOI / joi-md）+ 相同方式共享。题面为日文，未做翻译。每题的 source_url 指向 AtCoder 上的原题页，可在那里提交代码判题。\n')
    fh.write('> 难度为按题号位置估计（a/b 较易，c/d 中等，e/f 较难），并非官方难度。\n\n')
    for x in qs:
        head, body = x['stem'].split('\n\n', 1)
        fh.write(f"## {x['id']} {head}\n\n{body}\n\n")
        fh.write(f"答案：{x['answer']}\n")
        fh.write('知识点：' + ', '.join(x['concepts']) + '\n\n')
print(len(qs), 'questions;', len(fig_used), 'figures')
