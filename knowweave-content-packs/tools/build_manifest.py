import json, os, glob, datetime
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def qcount(path):
    try:
        d = json.load(open(os.path.join(ROOT, path), encoding='utf-8'))
        return len(d['questions'] if isinstance(d, dict) else d)
    except Exception:
        return None

def files_in(path, exts=None):
    out = []
    for dp, dn, fn in os.walk(os.path.join(ROOT, path)):
        for f in fn:
            if exts is None or f.endswith(tuple(exts)):
                out.append(os.path.relpath(os.path.join(dp, f), ROOT))
    return sorted(out)

packs = [
 {
  'id': 'digital-logic-zh', 'title': '数字逻辑中文选择题（80 题，带答案）',
  'kind': 'quiz', 'subjects': ['数字电路'], 'question_types': ['choice'],
  'difficulty': ['easy', 'medium'], 'language': 'zh', 'origin': 'imported',
  'license': 'MIT', 'license_file': 'licenses/dsh-digital-logic-lectern_MIT.txt',
  'attribution': 'dsh-digital-logic-lectern（刘柏铭 等）',
  'source_url': 'https://github.com/MoroboshiAo/dsh-digital-logic-lectern',
  'local_path': 'quiz/digital-logic-zh/', 'questions_file': 'quiz/digital-logic-zh/questions.json',
  'import_formats': ['json', 'markdown'],
 },
 {
  'id': 'digital-classic-kuphaldt', 'title': '数电经典题型：Kuphaldt Socratic 数字电路练习（155 题，英文原题，带答案与教师备注）',
  'kind': 'quiz', 'subjects': ['数字电路'], 'question_types': ['short'],
  'topics': ['二进制与数制', '逻辑门与真值表', '布尔代数与德摩根定律', '锁存器与触发器', '时序图', '计数器（同步/异步/级联/约翰逊）'],
  'difficulty': ['easy', 'medium', 'hard'], 'language': 'en', 'origin': 'imported',
  'license': 'CC BY 1.0', 'license_file': 'licenses/kuphaldt-socratic_CC-BY-1.0_notice.txt',
  'attribution': 'Tony R. Kuphaldt, Socratic Electronics',
  'source_url': 'https://www.ibiblio.org/kuphaldt/socratic/socratic.html',
  'local_path': 'quiz/digital-classic-kuphaldt/', 'questions_file': 'quiz/digital-classic-kuphaldt/questions.json',
  'import_formats': ['json', 'markdown'],
 },
 {
  'id': 'competition-joi-preliminary', 'title': '竞赛题：JOI 日本信息学奥赛 预选赛编程题（101 题，2006–2022，日文原题）',
  'kind': 'quiz', 'subjects': ['数据结构与算法', '编程'], 'question_types': ['programming'],
  'difficulty': ['easy', 'medium', 'hard'], 'language': 'ja', 'origin': 'imported',
  'license': 'CC BY-SA 4.0', 'license_file': 'licenses/joi-md_CC-BY-SA-4.0.txt',
  'attribution': 'JOI（日本情報オリンピック）/ joi-md',
  'source_url': 'https://github.com/joi-md/joi-md',
  'license_note': 'JOI 过去问题（2005/2006 年度起，含图表）按 CC BY-SA 4.0 公开：https://www2.ioi-jp.org/joi/task_license.html',
  'local_path': 'quiz/competition-joi-preliminary/', 'questions_file': 'quiz/competition-joi-preliminary/questions.json',
  'import_formats': ['json', 'markdown'],
 },
 {
  'id': 'exercism-classic', 'title': '经典编程练习：Exercism（34 题：进制转换、栈、链表、二分、二叉树、循环队列、背包等，英文，附标准测试用例）',
  'kind': 'code-practice', 'subjects': ['数据结构与算法', '编程'], 'question_types': ['programming'],
  'difficulty': ['easy', 'medium', 'hard'], 'language': 'en', 'origin': 'imported',
  'license': 'MIT', 'license_file': 'code-practice/exercism-classic/LICENSE',
  'attribution': 'Exercism problem-specifications',
  'source_url': 'https://github.com/exercism/problem-specifications',
  'local_path': 'code-practice/exercism-classic/', 'questions_file': 'code-practice/exercism-classic/questions.json',
  'import_formats': ['json', 'markdown'],
 },
 {
  'id': 'embedded-selfcheck-en', 'title': '嵌入式自测问答题（49 题，英文，源站无答案）',
  'kind': 'quiz', 'subjects': ['嵌入式'], 'question_types': ['short'],
  'difficulty': ['easy', 'medium'], 'language': 'en', 'origin': 'imported',
  'license': 'CC BY-SA 4.0', 'license_file': 'licenses/Learn-Embedded-Systems_CC-BY-SA-4.0.txt',
  'attribution': 'Learn Embedded Systems (erinjense)',
  'local_path': 'quiz/embedded-selfcheck-en/', 'questions_file': 'quiz/embedded-selfcheck-en/questions.json',
  'import_formats': ['json', 'markdown'],
 },
 {
  'id': 'embedded-zh-authored', 'title': '原创中文题：数字电路 + STM32/总线/中断（16 题）',
  'kind': 'quiz', 'subjects': ['数字电路', '嵌入式'], 'question_types': ['mixed'],
  'difficulty': ['easy', 'medium'], 'language': 'zh', 'origin': 'authored',
  'license': '原创（知络内容整理）', 'local_path': 'quiz/embedded-zh-authored/',
  'questions_file': 'quiz/embedded-zh-authored/questions.json', 'import_formats': ['json', 'markdown'],
 },
 {
  'id': 'ds-algo-zh-authored', 'title': '原创中文题：数据结构与算法（16 题）',
  'kind': 'quiz', 'subjects': ['数据结构与算法'], 'question_types': ['mixed'],
  'difficulty': ['easy', 'medium'], 'language': 'zh', 'origin': 'authored',
  'license': '原创（知络内容整理）', 'local_path': 'quiz/ds-algo-zh-authored/',
  'questions_file': 'quiz/ds-algo-zh-authored/questions.json', 'import_formats': ['json', 'markdown'],
 },
 {
  'id': 'notes-digital-logic-zh-lectern', 'title': '中文数字逻辑学习资料：7 章 + Verilog 附录 + 术语表 + 56 张配图',
  'kind': 'notes', 'subjects': ['数字电路'], 'language': 'zh', 'origin': 'imported',
  'license': 'MIT', 'license_file': 'licenses/dsh-digital-logic-lectern_MIT.txt',
  'source_url': 'https://github.com/MoroboshiAo/dsh-digital-logic-lectern',
  'local_path': 'notes/digital-logic-zh-lectern/', 'import_formats': ['kb-document'],
 },
 {
  'id': 'notes-embedded-en-les', 'title': '英文嵌入式学习路线 10 个模块 + 术语表',
  'kind': 'notes', 'subjects': ['嵌入式'], 'language': 'en', 'origin': 'imported',
  'license': 'CC BY-SA 4.0', 'license_file': 'licenses/Learn-Embedded-Systems_CC-BY-SA-4.0.txt',
  'local_path': 'notes/embedded-en-les/', 'import_formats': ['kb-document'],
 },
 {
  'id': 'notes-wikibooks-en', 'title': 'Wikibooks 数据结构 / 嵌入式 5 页（wikitext 源码）',
  'kind': 'notes', 'subjects': ['数据结构与算法', '嵌入式'], 'language': 'en', 'origin': 'imported',
  'license': 'CC BY-SA 4.0（与 GFDL 双许可）',
  'source_url': 'https://en.wikibooks.org/',
  'local_path': 'notes/wikibooks-en-wikitext/', 'import_formats': ['kb-document（需转 Markdown）'],
 },
 {
  'id': 'worksheets-kuphaldt-digital-pdf', 'title': 'Kuphaldt 数字电路练习册 PDF 5 份（逻辑门、布尔代数、二进制、触发器、计数器）',
  'kind': 'worksheet', 'subjects': ['数字电路'], 'language': 'en', 'origin': 'imported',
  'license': 'CC BY 1.0', 'license_file': 'licenses/kuphaldt-socratic_CC-BY-1.0_notice.txt',
  'source_url': 'https://www.ibiblio.org/kuphaldt/socratic/socratic.html',
  'local_path': 'worksheets/kuphaldt-digital-cc-by/', 'import_formats': ['kb-document (pdf)'],
 },
]
for p in packs:
    if 'questions_file' in p:
        p['question_count'] = qcount(p['questions_file'])
    fl = files_in(p['local_path'])
    p['file_count'] = len(fl)
    p['size_bytes'] = sum(os.path.getsize(os.path.join(ROOT, f)) for f in fl)
    p['on_box'] = True

manifest = {
 'generated': datetime.date.today().isoformat(),
 'root': ROOT,
 'difficulty_bands': {'easy': 'difficulty <= 0.35', 'medium': '0.35 < difficulty <= 0.65', 'hard': 'difficulty > 0.65'},
 'knowweave_import': {
   'quiz': '学习页题库导入 import_questions(set_id, text, fmt)，fmt = json | markdown | csv',
   'notes': '工坊知识库上传文档：.md .markdown .txt .html .htm .pdf .docx .csv .json',
 },
 'packs': packs,
 'link_only_sources': [
   {'name': '洛谷 Luogu', 'reason': '用户协议限个人非商业使用，不允许再分发题目'},
   {'name': 'AtCoder 题目（JOI 以外）', 'reason': '权利归 AtCoder / 出题方；JOI 题面因 JOI 官方采用 CC BY-SA 4.0 才可收录'},
   {'name': 'Codeforces', 'reason': '网站材料不得商业化使用'},
   {'name': '408 考研真题整理仓库', 'reason': '上传者不拥有试卷版权'},
 ],
}
json.dump(manifest, open(os.path.join(ROOT, 'MANIFEST.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
for p in packs:
    print(p['id'], p.get('question_count'), p['file_count'], p['size_bytes'])
