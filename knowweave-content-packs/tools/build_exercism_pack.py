import os, re, json, shutil
PACKS_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK_ROOT = os.environ.get('KW_PACKS_WORK', os.path.join(os.path.dirname(PACKS_ROOT), 'kw-packs-work'))
SRC = os.path.join(WORK_ROOT, 'ex_all', 'problem-specifications-main')
OUT = os.path.join(PACKS_ROOT, 'code-practice', 'exercism-classic')
# slug -> (中文主题, difficulty)
SEL = {
 'binary': ('进制转换（二进制→十进制）', 0.25),
 'octal': ('进制转换（八进制→十进制）', 0.25),
 'trinary': ('进制转换（三进制→十进制）', 0.25),
 'hexadecimal': ('进制转换（十六进制→十进制）', 0.25),
 'all-your-base': ('任意进制转换', 0.45),
 'roman-numerals': ('罗马数字', 0.35),
 'leap': ('条件判断（闰年）', 0.2),
 'collatz-conjecture': ('循环与递推', 0.25),
 'grains': ('递推 / 等比数列（棋盘麦粒）', 0.25),
 'hamming': ('字符串比较（汉明距离）', 0.25),
 'difference-of-squares': ('循环求和', 0.25),
 'sieve': ('素数筛（埃氏筛）', 0.35),
 'prime-factors': ('素因子分解', 0.35),
 'nth-prime': ('素数', 0.35),
 'largest-series-product': ('滑动窗口 / 连续子串', 0.45),
 'matching-brackets': ('栈（括号匹配）', 0.4),
 'list-ops': ('列表基本操作（不用内置函数）', 0.4),
 'linked-list': ('双向链表', 0.5),
 'simple-linked-list': ('单向链表 / 栈', 0.45),
 'flatten-array': ('递归（嵌套列表展平）', 0.35),
 'binary-search': ('二分查找', 0.4),
 'binary-search-tree': ('二叉搜索树', 0.55),
 'satellite': ('二叉树遍历（前序+中序还原树）', 0.65),
 'zipper': ('树的函数式游标（Zipper）', 0.75),
 'circular-buffer': ('循环队列 / 环形缓冲区', 0.55),
 'matrix': ('二维数组（矩阵行列读取）', 0.3),
 'spiral-matrix': ('二维数组（螺旋填充）', 0.5),
 'sublist': ('列表比较（子列表判定）', 0.4),
 'pascals-triangle': ('杨辉三角 / 递推', 0.35),
 'knapsack': ('动态规划（0/1 背包）', 0.7),
 'change': ('动态规划（找零）', 0.65),
 'word-count': ('字符串 / 哈希计数', 0.35),
 'run-length-encoding': ('字符串压缩（游程编码）', 0.4),
 'luhn': ('校验算法（Luhn）', 0.35),
}
os.makedirs(OUT, exist_ok=True)
shutil.copy(f'{SRC}/LICENSE', f'{OUT}/LICENSE')

def clean(md):
    md = re.sub(r'~~~~exercism/(\w+)\s*\n', lambda m: '> **' + {'note': 'Note', 'caution': 'Caution', 'advanced': 'Advanced'}[m.group(1)] + ':** ', md)
    md = md.replace('~~~~', '')
    md = re.sub(r'(?m)^#{1,6}\s+(.*)$', r'#### \1', md)
    return md.strip()

def toml_field(p, key):
    if not os.path.exists(p):
        return ''
    m = re.search(r'(?m)^' + key + r'\s*=\s*"(.*)"\s*$', open(p, encoding='utf-8').read())
    return m.group(1) if m else ''

qs = []
for slug, (topic, diff) in SEL.items():
    d = f'{SRC}/exercises/{slug}'
    od = f'{OUT}/{slug}'
    os.makedirs(od, exist_ok=True)
    for fn in os.listdir(d):
        if fn.endswith(('.md', '.json', '.toml')):
            shutil.copy(f'{d}/{fn}', f'{od}/{fn}')
    title = toml_field(f'{d}/metadata.toml', 'title') or slug
    parts = []
    for fn in ('introduction.md', 'instructions.md', 'description.md'):
        p = f'{d}/{fn}'
        if os.path.exists(p):
            parts.append(clean(open(p, encoding='utf-8').read()))
    body = '\n\n'.join(parts)
    n_cases = 0
    cp = f'{d}/canonical-data.json'
    if os.path.exists(cp):
        cd = json.load(open(cp, encoding='utf-8'))
        def count(c):
            if isinstance(c, dict):
                if 'cases' in c:
                    return sum(count(x) for x in c['cases'])
                return 1 if 'expected' in c else 0
            if isinstance(c, list):
                return sum(count(x) for x in c)
            return 0
        n_cases = count(cd.get('cases', []))
    qs.append({
        'id': f'exercism-{slug}',
        'stem': f'【Exercism 经典编程练习：{title}】（主题：{topic}）\n\n{body}',
        'qtype': 'short',
        'options': [],
        'answer': f'（编程题：编写程序实现上述要求' + (f'；参考测试用例 {n_cases} 个，见 code-practice/exercism-classic/{slug}/canonical-data.json' if n_cases else '') + '）',
        'explanation': '',
        'concepts': ['数据结构与算法', '编程练习', topic],
        'difficulty': diff,
        'source': 'Exercism problem-specifications（MIT License）',
        'source_url': f'https://github.com/exercism/problem-specifications/tree/main/exercises/{slug}',
        'license': 'MIT',
        'language': 'en',
        'origin': 'imported',
        'test_cases': n_cases,
    })
json.dump({'questions': qs}, open(f'{OUT}/questions.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
with open(f'{OUT}/questions.md', 'w', encoding='utf-8') as fh:
    fh.write(f'# 经典编程练习：Exercism problem-specifications（{len(qs)} 题，英文原题）\n\n')
    fh.write('> 来源：https://github.com/exercism/problem-specifications ，MIT License（见 LICENSE）。题面为英文。\n')
    fh.write('> 每题附官方题面（introduction/instructions 或 description）和 canonical-data.json 标准测试用例，可作为代码练习的题面与判题数据。\n\n')
    for x in qs:
        head, body = x['stem'].split('\n\n', 1)
        fh.write(f"## {x['id']} {head}\n\n{body}\n\n答案：{x['answer']}\n知识点：" + ', '.join(x['concepts']) + '\n\n')
print(len(qs), 'exercises; with tests:', sum(1 for q in qs if q['test_cases']))
