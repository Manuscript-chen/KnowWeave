#!/usr/bin/env python3
"""知络内容包按需取用脚本（只在本机盒子上运行，不改知络代码）。

用法：
  python3 tools/download_pack.py list [--subject S] [--difficulty D] [--type T] [--origin imported|authored] [--lang L]
  python3 tools/download_pack.py fetch PACK_ID [--out DIR]
  python3 tools/download_pack.py select --subject S [--difficulty easy|medium|hard] [--type choice|short|programming]
                                        [--origin imported|authored] [--lang zh|en|ja] [--limit N]
                                        [--format json,md,csv] [--out DIR] [--seed 0]

select 会从各题包里挑出符合条件的题目，合成一份可直接导入知络的题库文件
（JSON {"questions":[...]}、Markdown「## 」分题、CSV），并把题目引用的配图一起复制过去，
同时写出 ATTRIBUTION.txt（各来源的许可证与署名）。
"""
import argparse, csv, json, os, re, shutil, sys, random, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MANIFEST = os.path.join(ROOT, 'MANIFEST.json')

SUBJECT_ALIASES = {
    '数字电路': '数字电路', '数电': '数字电路', 'digital': '数字电路', 'digital-logic': '数字电路',
    '嵌入式': '嵌入式', 'embedded': '嵌入式',
    '数据结构': '数据结构与算法', '数据结构与算法': '数据结构与算法', '算法': '数据结构与算法',
    'ds': '数据结构与算法', 'algo': '数据结构与算法', 'ds-algo': '数据结构与算法',
    '编程': '编程', 'programming': '编程', 'code': '编程',
}
DIFF_ALIASES = {'easy': 'easy', '简单': 'easy', 'medium': 'medium', '中等': 'medium', 'hard': 'hard', '困难': 'hard', '难': 'hard'}
TYPE_ALIASES = {
    'choice': 'choice', '选择': 'choice', '选择题': 'choice', 'multi': 'multi',
    'short': 'short', '简答': 'short', '问答': 'short', 'blank': 'blank', '填空': 'blank',
    'numeric': 'numeric', 'judge': 'judge', '判断': 'judge',
    'programming': 'programming', '编程': 'programming', '编程题': 'programming', '竞赛': 'competition', 'competition': 'competition',
    'classic': 'classic', '经典': 'classic',
}

def load_manifest():
    return json.load(open(MANIFEST, encoding='utf-8'))

def band(d):
    d = 0.5 if d is None else float(d)
    return 'easy' if d <= 0.35 else ('medium' if d <= 0.65 else 'hard')

def norm(v, table, name):
    if v is None:
        return None
    k = v.strip().lower() if v.isascii() else v.strip()
    if k in table:
        return table[k]
    sys.exit(f'无法识别的{name}: {v}；可选：{", ".join(sorted(set(table.values())))}')

def pack_questions(p):
    qf = p.get('questions_file')
    if not qf:
        return []
    d = json.load(open(os.path.join(ROOT, qf), encoding='utf-8'))
    qs = d['questions'] if isinstance(d, dict) else d
    out = []
    for q in qs:
        q = dict(q)
        q['_pack'] = p['id']
        q['_license'] = p.get('license', '')
        q['_origin'] = q.get('origin') or p.get('origin', 'imported')
        if p['id'] in ('competition-joi-preliminary', 'exercism-classic'):
            q['_type'] = 'programming'
        else:
            q['_type'] = q.get('qtype', 'short')
        q['_classic'] = p['id'] in ('digital-classic-kuphaldt', 'exercism-classic', 'digital-logic-zh')
        q['_competition'] = p['id'] == 'competition-joi-preliminary'
        out.append(q)
    return out

def match(q, p, subj, diff, typ, origin, lang):
    if subj and subj not in p.get('subjects', []):
        return False
    if diff and band(q.get('difficulty')) != diff:
        return False
    if typ == 'classic':
        if not q['_classic']:
            return False
    elif typ == 'programming':
        if q['_type'] != 'programming':
            return False
    elif typ == 'competition':
        if not q['_competition']:
            return False
    elif typ and q.get('qtype') != typ:
        return False
    if origin and q['_origin'] != origin:
        return False
    if lang and p.get('language') != lang:
        return False
    return True

def cmd_list(a):
    m = load_manifest()
    subj = norm(a.subject, SUBJECT_ALIASES, '科目')
    diff = norm(a.difficulty, DIFF_ALIASES, '难度')
    typ = norm(a.type, TYPE_ALIASES, '题型')
    print(f"{'pack id':32} {'题数':>5}  {'语言':4} {'来源性质':8} {'许可证':18} 标题")
    for p in m['packs']:
        qs = pack_questions(p)
        if qs:
            n = sum(1 for q in qs if match(q, p, subj, diff, typ, a.origin, a.lang))
            if n == 0:
                continue
        else:
            if typ or diff or a.origin == 'authored' and p.get('origin') != 'authored':
                continue
            if subj and subj not in p.get('subjects', []):
                continue
            if a.lang and p.get('language') != a.lang:
                continue
            if a.origin and p.get('origin') != a.origin:
                continue
            n = '-'
        print(f"{p['id']:32} {str(n):>5}  {p.get('language',''):4} {p.get('origin',''):8} {p.get('license',''):18} {p['title']}")
    print('\n难度分档：', json.dumps(m['difficulty_bands'], ensure_ascii=False))

def copy_pack(p, out):
    src = os.path.join(ROOT, p['local_path'])
    dst = os.path.join(out, p['id'])
    if os.path.abspath(src) == os.path.abspath(dst):
        return dst
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    lf = p.get('license_file')
    if lf and os.path.exists(os.path.join(ROOT, lf)) and not os.path.exists(os.path.join(dst, os.path.basename(lf))):
        shutil.copy(os.path.join(ROOT, lf), dst)
    return dst

def write_attribution(packs, path):
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('来源与许可证\n\n')
        seen = set()
        for p in packs:
            if p['id'] in seen:
                continue
            seen.add(p['id'])
            fh.write(f"- {p['title']}\n  许可证：{p.get('license','')}")
            if p.get('attribution'):
                fh.write(f"；署名：{p['attribution']}")
            if p.get('source_url'):
                fh.write(f"；来源：{p['source_url']}")
            fh.write('\n')
            if p.get('license_note'):
                fh.write(f"  说明：{p['license_note']}\n")

def cmd_fetch(a):
    m = load_manifest()
    p = next((x for x in m['packs'] if x['id'] == a.pack_id), None)
    if not p:
        sys.exit('没有这个包：' + a.pack_id + '\n可用：' + ', '.join(x['id'] for x in m['packs']))
    out = a.out or os.path.join(ROOT, 'exports')
    os.makedirs(out, exist_ok=True)
    dst = copy_pack(p, out)
    write_attribution([p], os.path.join(dst, 'ATTRIBUTION.txt'))
    z = shutil.make_archive(dst, 'zip', out, p['id'])
    print(f"已取出 {p['id']} → {dst}\n压缩包：{z}")

FIG_RE = re.compile(r'!\[[^\]]*\]\((figures/[^)\s]+)\)')

def to_markdown(qs, title):
    lines = [f'# {title}', '']
    for i, q in enumerate(qs, 1):
        stem = q['stem']
        lines.append(f"## 第{i}题 {q.get('id','')}".rstrip())
        lines.append('')
        lines.append(stem)
        lines.append('')
        for j, opt in enumerate(q.get('options') or []):
            lines.append(f"{chr(65+j)}. {opt}")
        if q.get('options'):
            lines.append('')
        lines.append('答案：' + (q.get('answer') or ''))
        if q.get('explanation'):
            lines.append('解析：' + q['explanation'])
        if q.get('concepts'):
            lines.append('知识点：' + ', '.join(q['concepts']))
        lines.append('')
    return '\n'.join(lines)

def cmd_select(a):
    m = load_manifest()
    subj = norm(a.subject, SUBJECT_ALIASES, '科目')
    diff = norm(a.difficulty, DIFF_ALIASES, '难度')
    typ = norm(a.type, TYPE_ALIASES, '题型')
    pool = []
    packs_by_id = {p['id']: p for p in m['packs']}
    for p in m['packs']:
        for q in pack_questions(p):
            if match(q, p, subj, diff, typ, a.origin, a.lang):
                pool.append(q)
    if a.seed is not None:
        random.Random(a.seed).shuffle(pool)
    if a.limit:
        pool = pool[:a.limit]
    tag = '-'.join(x for x in [subj, diff, typ, a.origin, a.lang] if x) or 'all'
    out = a.out or os.path.join(ROOT, 'exports', 'select-' + tag)
    os.makedirs(out, exist_ok=True)
    os.makedirs(os.path.join(out, 'figures'), exist_ok=True)
    clean = []
    figs = 0
    used_packs = []
    for q in pool:
        p = packs_by_id[q['_pack']]
        used_packs.append(p)
        c = {k: v for k, v in q.items() if not k.startswith('_')}
        c.setdefault('origin', q['_origin'])
        for field in ('stem', 'answer', 'explanation'):
            if not isinstance(c.get(field), str):
                continue
            def rep(mm):
                nonlocal figs
                rel = mm.group(1)
                src = os.path.join(ROOT, p['local_path'], rel)
                name = f"{p['id']}__{os.path.basename(rel)}"
                if os.path.exists(src):
                    shutil.copy(src, os.path.join(out, 'figures', name))
                    figs += 1
                return f"![{''}](figures/{name})"
            c[field] = FIG_RE.sub(rep, c[field])
        clean.append(c)
    if not os.listdir(os.path.join(out, 'figures')):
        os.rmdir(os.path.join(out, 'figures'))
    fmts = [f.strip() for f in a.format.split(',') if f.strip()]
    title = '知络按需题包：' + tag + f'（{len(clean)} 题）'
    written = []
    if 'json' in fmts:
        fp = os.path.join(out, 'questions.json')
        json.dump({'questions': clean}, open(fp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        written.append(fp)
    if 'md' in fmts or 'markdown' in fmts:
        fp = os.path.join(out, 'questions.md')
        open(fp, 'w', encoding='utf-8').write(to_markdown(clean, title))
        written.append(fp)
    if 'csv' in fmts:
        fp = os.path.join(out, 'questions.csv')
        with open(fp, 'w', encoding='utf-8-sig', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['stem', 'qtype', 'options', 'answer', 'explanation', 'concepts', 'difficulty', 'source', 'source_url'])
            for c in clean:
                w.writerow([c.get('stem', ''), c.get('qtype', ''), '|'.join(c.get('options') or []), c.get('answer', ''),
                            c.get('explanation', ''), '|'.join(c.get('concepts') or []), c.get('difficulty', ''),
                            c.get('source', ''), c.get('source_url', '')])
        written.append(fp)
    write_attribution(used_packs, os.path.join(out, 'ATTRIBUTION.txt'))
    import collections
    by_pack = collections.Counter(q['_pack'] for q in pool)
    by_origin = collections.Counter(q['_origin'] for q in pool)
    print(f'选出 {len(clean)} 题（条件：{tag}）→ {out}')
    print('  按包：' + json.dumps(by_pack, ensure_ascii=False))
    print('  按来源性质：' + json.dumps({'imported': by_origin.get('imported', 0), 'authored': by_origin.get('authored', 0)}))
    print(f'  配图：{figs} 张')
    for w in written:
        print('  文件：' + w)

def main():
    ap = argparse.ArgumentParser(description='知络内容包按需取用')
    sp = ap.add_subparsers(dest='cmd', required=True)
    l = sp.add_parser('list')
    f = sp.add_parser('fetch')
    s = sp.add_parser('select')
    for x in (l, s):
        x.add_argument('--subject')
        x.add_argument('--difficulty')
        x.add_argument('--type')
        x.add_argument('--origin', choices=['imported', 'authored'])
        x.add_argument('--lang', choices=['zh', 'en', 'ja'])
    f.add_argument('pack_id')
    f.add_argument('--out')
    s.add_argument('--limit', type=int)
    s.add_argument('--seed', type=int)
    s.add_argument('--format', default='json,md')
    s.add_argument('--out')
    a = ap.parse_args()
    {'list': cmd_list, 'fetch': cmd_fetch, 'select': cmd_select}[a.cmd](a)

if __name__ == '__main__':
    main()
