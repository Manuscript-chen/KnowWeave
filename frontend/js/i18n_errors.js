/* 知络 KnowWeave · 模块化双语结构化错误与状态通知词典（zh-CN / en）
 * - 统一承载后端 AppError.error_code 与 SSE error/notice 通知码的前端本地化渲染
 * - 支持 {key} 参数插值；未命中已知错误码时平滑回退至 detail / message
 * - 严格保持 zh-CN 与 en 键集合 100% 对等且零重复键
 */

export const ERROR_MESSAGES = {
  'zh-CN': {
    ERR_UNKNOWN: '发生未知错误，请稍后重试',
    ERR_INTERNAL: '服务内部处理异常：{reason}',
    ERR_INVALID_REQUEST: '请求格式无效，请检查输入参数',
    ERR_INVALID_PARAM: '参数 {field} 无效',
    ERR_MISSING_PARAM: '缺少必填参数：{field}',
    ERR_OUT_OF_RANGE: '参数 {field} 超出允许范围（{min}–{max}）',
    ERR_VALIDATION: '输入校验未通过：{reason}',
    ERR_UNAUTHORIZED: '身份认证失败或凭证已过期，请重新配对或检查密钥',
    ERR_FORBIDDEN: '当前操作未被授权：{target}',
    ERR_NOT_FOUND: '未找到请求的资源：{resource}',
    ERR_CONFLICT: '操作与当前状态冲突：{reason}',
    ERR_RATE_LIMITED: '请求过于频繁，请在 {seconds} 秒后重试',
    ERR_QUOTA_EXCEEDED: '今日配额已达上限（已用 {used} / 上限 {limit}）',
    ERR_HTTP_STATUS: '服务响应异常（HTTP {status}）',
    ERR_NETWORK_ERROR: '网络连接失败，请检查本地服务或网络状态',
    ERR_NETWORK_TIMEOUT: '请求超时（{seconds} 秒），请检查后台服务或网络连接',
    ERR_OFFLINE_UNCONFIGURED: '当前尚未连接电脑或配置可用模型，请先前往设置完成连接或密钥配置',
    ERR_MOBILE_LOOPBACK: '手机端不能填写本机回环地址，请使用自动发现或电脑配对码',
    ERR_AIRGAPPED_OFFLINE: '当前处于纯断网模式，已拦截外部网络请求',
    ERR_PRIVATE_VAULT_ISOLATED: '私密目录内容受隔离保护，无法参与该外部或索引操作',
    ERR_SSRF_BLOCKED: '目标地址属于受限内网或非法网段，已按安全策略拦截',
    ERR_FILE_NOT_FOUND: '文件不存在：{path}',
    ERR_FILE_TOO_LARGE: '文件体积超出限制（最大 {max_mb} MB）',
    ERR_UNSUPPORTED_FORMAT: '不支持的文件或数据格式：{format}',
    ERR_PERMISSION_DENIED: '没有权限访问或修改：{target}',
    ERR_PERMISSION_EXPIRED: '该工具执行授权已过期或已处理，请重新发起确认',
    ERR_STREAM_FAILED: '流式生成连接中断：{reason}',
    ERR_MODEL_UNAVAILABLE: '当前模型服务暂不可用（{provider}），请检查密钥与网络设置',
    ERR_CONFIG_BOOL_NOT_INT: '布尔值不能作为整数配置项',
    ERR_CONFIG_BOOL_NOT_FLOAT: '布尔值不能作为数值配置项',
    ERR_CONFIG_NOT_FINITE: '配置项必须是有限实数',
    ERR_CONFIG_EXAM_DATE_INVALID: '日期字段 {field} 格式应为 YYYY-MM-DD',
    ERR_DB_INTEGRITY_FAILED: '数据库迁移后完整性校验失败：{detail}',
    ERR_URL_EMPTY: '目标 URL 不能为空',
    ERR_URL_TOO_LONG: '目标 URL 过长，已拒绝请求',
    ERR_URL_SCHEME_UNSUPPORTED: '仅支持 http 或 https 协议地址',
    ERR_URL_HOST_INVALID: '目标地址主机名无效',
    ERR_SSRF_BLOCKED_HOST: '安全策略禁止访问本机或云元数据主机：{host}',
    ERR_SSRF_LAN_BLOCKED: '安全策略禁止访问局域网域名：{host}',
    ERR_SSRF_BLOCKED_IP: '安全策略禁止访问受限 IP 地址：{host}',
    ERR_SSRF_DNS_EMPTY: '域名解析结果为空，已按安全策略拦截：{host}',
    ERR_SSRF_DNS_PRIVATE: '目标域名解析到受限内网或保留地址，已拦截：{host}',
    ERR_SSRF_DNS_FAILED: '目标域名无法解析，已按安全策略拦截：{host}',
    ERR_SSRF_TOO_MANY_REDIRECTS: '重定向次数过多，已安全停止请求',
    ERR_VAULT_YAML_UNEXPECTED_END: 'Frontmatter YAML 意外结束',
    ERR_VAULT_YAML_UNCLOSED_LIST: 'Frontmatter 列表未闭合',
    ERR_VAULT_YAML_LIST_SYNTAX: 'Frontmatter 列表语法错误',
    ERR_VAULT_YAML_UNCLOSED_DICT: 'Frontmatter 字典未闭合',
    ERR_VAULT_YAML_DICT_SYNTAX: 'Frontmatter 字典语法错误',
    ERR_VAULT_YAML_UNCLOSED_QUOTE: 'Frontmatter 引号未闭合',
    ERR_VAULT_FRONTMATTER_NOT_DICT: 'frontmatter 必须是键值字典',
    ERR_VAULT_PATH_NOT_STRING: '笔记路径必须是字符串',
    ERR_VAULT_PATH_ILLEGAL_CHARS: '路径包含非法字符：{path}',
    ERR_VAULT_PATH_ABSOLUTE: '不允许使用绝对路径：{path}',
    ERR_VAULT_PATH_TRAVERSAL: '路径不能包含上级目录跳转（..）：{path}',
    ERR_VAULT_PATH_HIDDEN: '不允许访问隐藏文件或目录：{path}',
    ERR_VAULT_PATH_TRAILING_CHAR: '路径段不能以空格或点结尾：{path}',
    ERR_VAULT_PATH_RESERVED: '路径包含系统保留文件名：{name}',
    ERR_VAULT_PATH_EMPTY: '笔记路径不能为空',
    ERR_VAULT_PATH_ESCAPE: '路径越出笔记库目录范围：{path}',
    ERR_VAULT_CONTENT_REQUIRED: '需要提供 content 或 frontmatter/body 内容',
    ERR_VAULT_CONTENT_NOT_STRING: '笔记正文 content 必须是字符串',
    ERR_VAULT_TARGET_IS_DIR: '目标路径是一个目录：{path}',
    ERR_VAULT_CHANGES_NOT_DICT: 'frontmatter 变更项 changes 必须是字典',
    ERR_VAULT_NOTE_NOT_FOUND: '笔记不存在：{path}',
    ERR_VAULT_TEXT_NOT_STRING: '追加文本 text 必须是字符串',
    ERR_VAULT_TARGET_EXISTS: '目标路径已存在：{path}',
    ERR_VAULT_FILE_EXISTS: '已存在同名文件：{path}',
    ERR_VAULT_EMBED_EMPTY: '查询向量嵌入结果为空',
    ERR_VAULT_EMBED_MISMATCH: '批量向量嵌入返回数量不匹配',
    ERR_VAULT_CANVAS_NOT_FOUND: '画布不存在：{path}',
    ERR_VAULT_CANVAS_INVALID_JSON: '画布 JSON 格式无效：{reason}',
    ERR_VAULT_CANVAS_NOT_OBJECT: '画布顶层数据必须是 JSON 对象',
    ERR_VAULT_CANVAS_ARRAYS_REQUIRED: '画布的 nodes 与 edges 必须是数组',
    ERR_VAULT_CANVAS_NODE_ID_INVALID: '每个画布节点都必须有非空字符串 id',
    ERR_VAULT_CANVAS_NODE_ID_DUPLICATE: '画布节点 id 重复：{id}',
    ERR_VAULT_CANVAS_NODE_TYPE_INVALID: '画布节点类型无效：{type}',
    ERR_VAULT_CANVAS_NODE_COORD_INVALID: '节点 {id} 的 {field} 必须是数字',
    ERR_VAULT_CANVAS_FILE_MISSING: '文件节点 {id} 缺少 file 路径',
    ERR_VAULT_CANVAS_URL_MISSING: '链接节点 {id} 缺少 url 地址',
    ERR_VAULT_CANVAS_EDGE_ID_INVALID: '每条画布连线都必须有非空字符串 id',
    ERR_VAULT_CANVAS_EDGE_ID_DUPLICATE: '画布连线 id 重复：{id}',
    ERR_VAULT_CANVAS_EDGE_REF_MISSING: '连线 {id} 引用了不存在的节点',
    ERR_VAULT_CANVAS_EDGE_SIDE_INVALID: '连线 {id} 的连接方向 {side} 无效',
    ERR_VAULT_TRASH_PATH_INVALID: '非法的回收站路径',
    ERR_VAULT_TRASH_NOT_FOUND: '回收站中未找到该笔记：{path}',
    ERR_GRAPH_CONCEPT_NAME_EMPTY: '概念名称不能为空',
    ERR_GRAPH_CONCEPT_NAME_TOO_LONG: '概念名称过长（最多 {max} 字符）',
    ERR_GRAPH_SUBJECT_TOO_LONG: '学科名称过长（最多 {max} 字符）',
    ERR_GRAPH_ALIASES_NOT_LIST: '概念别名 aliases 必须是字符串列表',
    ERR_GRAPH_CONCEPT_KIND_INVALID: '未知概念类型：{kind}（可选：{allowed}）',
    ERR_GRAPH_STATUS_INVALID: '未知掌握状态：{status}（可选：{allowed}）',
    ERR_GRAPH_LINK_TYPE_INVALID: '未知关系类型：{type}（可选：{allowed}）',
    ERR_GRAPH_NUMBER_REQUIRED: '字段 {field} 必须是数字',
    ERR_GRAPH_NAN_FORBIDDEN: '字段 {field} 不能为 NaN',
    ERR_GRAPH_NOTE_PATH_INVALID: '非法笔记路径：{path}',
    ERR_GRAPH_NOTE_PATH_TRAVERSAL: '笔记路径不能包含上级跳转（..）：{path}',
    ERR_GRAPH_CONCEPT_NOT_FOUND: '概念不存在：{id}',
    ERR_GRAPH_FIELDS_NOT_DICT: '更新字段 fields 必须是字典对象',
    ERR_GRAPH_FIELDS_IMMUTABLE: '存在不可修改的字段：{fields}',
    ERR_GRAPH_CONCEPT_DUPLICATE: '同一学科下已存在同名概念',
    ERR_GRAPH_MERGE_SELF: '不能将概念与自身合并',
    ERR_GRAPH_MERGE_NOT_FOUND: '要合并的概念不存在',
    ERR_GRAPH_EVENT_TYPE_INVALID: '不支持的学习行为事件类型：{event_type}',
    ERR_GRAPH_LINK_SELF_OR_EMPTY: '关系两端必须是两个不同的概念',
    ERR_GRAPH_LINK_ENDPOINT_MISSING: '关系端点概念不存在',
    ERR_GRAPH_LINK_NOT_FOUND: '概念关系不存在：{id}',
    ERR_GRAPH_HOPS_MIN: '跳数 hops 必须大于或等于 {min}',
    ERR_GRAPH_SEEDS_NOT_LIST: '种子概念 seed_ids 必须是列表',
    ERR_GRAPH_K_MIN: '参数 k 必须大于或等于 {min}',
    ERR_GRAPH_ALPHA_RANGE: '阻尼系数 alpha 必须在 (0, 1) 之间',
    ERR_GRAPH_WEIGHT_NEGATIVE: '关系边权不能为负数',
    ERR_GRAPH_PYRAMID_LEVEL_INVALID: '摘要层级 level 必须是 1、2 或 3',
    ERR_LEARN_DRAFT_KIND_INVALID: '不支持的草稿类型：{kind}',
    ERR_LEARN_DRAFT_NOT_FOUND: '草稿不存在：{id}',
    ERR_LEARN_FSRS_RETENTION_RANGE: '目标记忆保持率必须在 (0, 1) 之间',
    ERR_LEARN_CARD_KIND_EMPTY: '复习卡类型 kind 不能为空',
    ERR_LEARN_CARD_REF_EMPTY: '复习卡关联对象 ref_id 不能为空',
    ERR_LEARN_CARD_NOT_FOUND: '复习卡片不存在：{card_id}',
    ERR_LEARN_CARD_RATING_INVALID: '复习评分 rating 必须是 1 到 4 的整数',
    ERR_LEARN_FIELD_NOT_STR_LIST: '字段 {field} 必须是字符串列表',
    ERR_LEARN_CHANGES_NOT_OBJECT: '变更参数 changes 必须是对象',
    ERR_LEARN_PROFILE_UNKNOWN_FIELDS: '存在未知的学习画像字段：{fields}',
    ERR_LEARN_ABILITIES_NOT_DICT: '学科能力 abilities 必须是映射对象',
    ERR_LEARN_ABILITY_VALUE_INVALID: '学科 {subject} 的能力值无效：{value}',
    ERR_LEARN_PREFS_NOT_OBJECT: '学习偏好 prefs 必须是对象',
    ERR_LEARN_PREF_UNKNOWN: '未知的学习偏好项：{key}',
    ERR_LEARN_PREF_VALUE_INVALID: '偏好 {key} 的取值无效（可选：{allowed}）',
    ERR_LEARN_DAILY_MINUTES_NOT_INT: '每日学习时长 daily_minutes 必须是整数',
    ERR_LEARN_DAILY_MINUTES_RANGE: '每日学习时长 daily_minutes 应在 {min}–{max} 分钟之间',
    ERR_LEARN_STRATEGY_UNKNOWN: '未知的教学策略：{strategy}',
    ERR_LEARN_REWARD_INVALID: '策略奖励值 reward 必须是 0 到 1 之间的数值',
    ERR_LEARN_REWARD_RANGE: '策略奖励值 reward 必须在 0 到 1 之间',
    ERR_LEARN_SIGNAL_UNKNOWN: '未知的学习信号类型：{kind}（可选：{allowed}）',
    ERR_LEARN_SIGNAL_VALUE_INVALID: '学习信号数值 value 必须是 0 到 1 之间的数字',
    ERR_LEARN_HABIT_ACTION_INVALID: '习惯操作 action 仅支持 upsert 或 disable',
    ERR_LEARN_HABIT_TEXT_EMPTY: '教学习惯内容 text 不能为空',
    ERR_LEARN_SET_NAME_EMPTY: '题集名称不能为空',
    ERR_LEARN_SET_NOT_FOUND: '题集不存在：{set_id}',
    ERR_LEARN_FIELD_NOT_LIST: '字段 {field} 必须是列表',
    ERR_LEARN_QUESTION_FIELD_UNKNOWN: '未知题目字段：{field}',
    ERR_LEARN_QUESTION_STEM_EMPTY: '题目题干不能为空',
    ERR_LEARN_QUESTION_TYPE_INVALID: '题型无效（可选：{allowed}）',
    ERR_LEARN_DIFFICULTY_INVALID: '题目难度 difficulty 必须是 0 到 1 之间的数值',
    ERR_LEARN_QUESTION_NOT_FOUND: '题目不存在：{question_id}',
    ERR_LEARN_FIELDS_NOT_OBJECT: '更新字段 fields 必须是对象',
    ERR_LEARN_JSON_PARSE_FAILED: 'JSON 解析失败：{reason}',
    ERR_LEARN_JSON_FORMAT_INVALID: 'JSON 必须是题目数组或包含 questions 列表的对象',
    ERR_LEARN_CSV_STEM_MISSING: 'CSV 文件必须包含表头，且至少包含 stem 列',
    ERR_LEARN_IMPORT_FMT_INVALID: '导入格式 fmt 仅支持 markdown、json 或 csv',
    ERR_LEARN_IMPORT_TOO_LARGE: '导入内容体积超过 {max_mb} MB 上限',
    ERR_LEARN_CONCEPT_EMPTY: '知识点 concept 不能为空',
    ERR_LEARN_COUNT_RANGE: '题目数量 n 应在 {min}–{max} 之间',
    ERR_LEARN_ANSWER_TOO_LONG: '作答内容过长（最多 {max} 字符）',
    ERR_LEARN_CAUSE_INVALID: '错因类型无效（可选：{allowed}）',
    ERR_LEARN_CONCEPT_IDS_NOT_LIST: 'concept_ids 必须是列表',
    ERR_LEARN_BANK_NOT_FOUND: '未找到指定题库包：{bank_id}',
    ERR_LEARN_DATE_FORMAT_INVALID: '日期格式应为 YYYY-MM-DD',
    ERR_LEARN_GOAL_FIELD_UNKNOWN: '未知学习目标字段：{field}',
    ERR_LEARN_GOAL_TITLE_EMPTY: '学习目标标题不能为空',
    ERR_LEARN_CONCEPTS_NOT_LIST: '关联概念 concepts 必须是列表',
    ERR_LEARN_GOAL_NOT_FOUND: '学习目标不存在：{goal_id}',
    ERR_LEARN_PARKING_NAME_EMPTY: '稍后学习条目名称不能为空',
    ERR_LEARN_PARKING_NOT_FOUND: '稍后学习条目不存在：{parking_id}',
    ERR_LEARN_PREREQ_EMPTY: '前置概念名称不能为空',
    ERR_LEARN_PLAN_TARGET_REQUIRED: '计划调整动作 {action} 必须提供 target 参数',
    ERR_LEARN_PLAN_MINUTES_REQUIRED: '调整今日时长 set_budget 必须提供 minutes 参数',
    ERR_LEARN_PLAN_ACTION_UNSUPPORTED: '不支持的计划调整动作：{action}',
    ERR_LEARN_BLOCK_INDEX_NOT_INT: '任务块索引 index 必须是整数',
    ERR_LEARN_BLOCK_INDEX_OUT_OF_RANGE: '任务块索引越界（当前共 {total} 个任务块）',
    ERR_LEARN_MONTH_INVALID: '月份必须在 01–12 之间',
    ERR_STORE_PACK_NOT_FOUND: '未找到资源包：{pack_id}',
    ERR_STORE_PACK_NOT_INSTALLED: '资源包尚未安装：{pack_id}',
    ERR_STORE_TARGET_NOT_FOUND: '未找到题包、资料包或题集：{pack_id}',
    ERR_STORE_EXTERNAL_LINK_ONLY: '该来源仅支持外部网站打开，受许可证限制不提供站内下载或缓存',
    ERR_STORE_SEED_QUIZ_EMPTY: '本地种子题包文件缺失或为空：{pack_id}',
    ERR_STORE_SEED_DIR_MISSING: '本地种子资料目录缺失：{pack_id}',
    ERR_STORE_BUILTIN_BANK_NOT_FOUND: '未找到内置基础题库',
    ERR_STORE_BUILTIN_KB_NOT_FOUND: '未找到内置知识库',
    ERR_STORE_REMOTE_URL_MISSING: '远程资料包未配置下载地址',
    ERR_STORE_SHA256_MISMATCH: '内容包「{title}」SHA-256 校验不匹配（期望 {expected}…，实际 {actual}…），已中止导入',
    ERR_STORE_REMOTE_FETCH_FAILED: '远程资料包「{title}」拉取失败：{reason}。请检查网络或代理，或改用内置离线包',
    ERR_STORE_PACK_TEXT_EMPTY: '该资料包没有可导入的文本内容',
    ERR_STORE_SELECT_NO_MATCH: '当前筛选条件下没有匹配到题目，请放宽学科、难度或题型条件',
    ERR_STORE_IMPORT_EMPTY: '导入内容不能为空，请粘贴或选择有效的 JSON / Markdown / CSV 题目文件',
    ERR_STORE_QUESTION_IMPORT_FAILED: '题目导入失败：{reason}',
    ERR_STORE_FILES_REQUIRED: '请至少选择一个资料文件',
    ERR_STORE_DOC_IMPORT_FAILED: '资料导入失败：{reason}',
    ERR_STORE_TRANSLATE_EMPTY: '未找到可翻译的题目或资料',
    ERR_BUDGET_AUX_CALL_LIMIT: '今日辅助任务调用次数已达上限（{used}/{limit} 次），将于 {rollover_hour} 自动清零重算',
    ERR_EXTRACT_FAILED: '公开资料抽取失败',
    ERR_EXTRACT_AUTH_BYPASS_FORBIDDEN: '仅允许注册声明 no_auth_bypass=True 的合规免登录公开源解析插件',
    ERR_EXTRACT_PLUGIN_NOT_CALLABLE: '插件 extractor 必须是可调用对象',
    ERR_EXTRACT_PLUGIN_NOT_FOUND: '未找到公开源解析插件：{plugin_id}',
    ERR_EXTRACT_ACCESS_RESTRICTED: '该页面返回 HTTP {status}（需要登录、付费或受限），知络仅支持免登录公开教育资源',
    ERR_EXTRACT_LOGIN_WALL_BLOCKED: '检测到该网页包含登录表单、验证码或付费墙拦截，知络严禁绕过限制，已停止提取',
    ERR_EXTRACT_URL_EMPTY: '请输入公开教育网页链接（http:// 或 https://）',
    ERR_EXTRACT_URL_INVALID: '网页链接格式无效',
    ERR_EXTRACT_URL_CREDENTIALS_FORBIDDEN: '禁止在公开网页链接中附带账号或密码凭据；知络仅支持免登录公开页面',
    ERR_EXTRACT_WEB_UNREACHABLE: '无法访问该公开网页：{reason}',
    ERR_EXTRACT_WEB_TOO_LARGE: '公开网页响应体超过 {max_mb} MB 上限，已安全中止',
    ERR_EXTRACT_WEB_HTTP_ERROR: '公开网页返回 HTTP {status}，无法提取内容',
    ERR_EXTRACT_WEB_NO_ITEMS: '未在该公开网页中识别到可抽取的学习题目或知识点正文',
    ERR_EXTRACT_PDF_EMPTY: 'PDF 文件内容为空',
    ERR_EXTRACT_PDF_TOO_LARGE: 'PDF 文件超过 {max_mb} MB 上限',
    ERR_EXTRACT_PDF_PARSE_FAILED: '无法解析该公开 PDF：{reason}',
    ERR_EXTRACT_PDF_NO_TEXT: '未在该公开 PDF 中提取到有效文本内容（扫描版图片 PDF 需先 OCR）',
    ERR_EXTRACT_PDF_NO_ITEMS: '未能从该公开 PDF 中识别到可抽取的题目条目',
    ERR_KB_CATALOG_NOT_FOUND: '未找到知识库目录项：{catalog_id}',
    ERR_INGEST_PYPDF_MISSING: '未安装 pypdf 依赖，无法解析 PDF 文件',
    ERR_INGEST_PDF_ENCRYPTED: 'PDF 文件已加密，请先解密后再导入',
    ERR_INGEST_PDF_PARSE_FAILED: 'PDF 解析失败：{reason}',
    ERR_INGEST_DOCX_INVALID_ZIP: '不是有效的 DOCX 文件（无法作为压缩包打开）',
    ERR_INGEST_DOCX_MISSING_XML: '不是有效的 DOCX 文件（缺少 word/document.xml）',
    ERR_INGEST_DOCX_TOO_LARGE: 'DOCX 正文解压后体积超出安全上限',
    ERR_INGEST_DOCX_PARSE_FAILED: 'DOCX 解析失败：{reason}',
    ERR_INGEST_JSON_PARSE_FAILED: 'JSON 解析失败：{reason}',
    ERR_INGEST_DATA_NOT_BYTES: '文件内容 data 必须是字节流',
    ERR_INGEST_FORMAT_UNSUPPORTED: '不支持的文件格式：{ext}（支持：{supported}）',
    ERR_KB_CHUNK_SIZE_NOT_INT: '切块大小 chunk_size 必须是整数',
    ERR_KB_CHUNK_SIZE_RANGE: '切块大小 chunk_size 必须在 {min}–{max} 之间',
    ERR_KB_NAME_NOT_STRING: '知识库名称必须是字符串',
    ERR_KB_NAME_EMPTY: '知识库名称不能为空',
    ERR_KB_NAME_TOO_LONG: '知识库名称过长（最多 {max} 字符）',
    ERR_KB_FIELDS_NOT_DICT: '更新字段 fields 必须是字典',
    ERR_KB_NOT_FOUND: '知识库不存在：{kb_id}',
    ERR_KB_META_NOT_DICT: '知识库元信息 meta 必须是字典',
    ERR_KB_TEXT_NOT_STRING: '文档正文 text 必须是字符串',
    ERR_KB_INPUT_REQUIRED: '需要提供文档文本 text，或同时提供 filename 与文件内容 data',
    ERR_KB_NO_INDEXABLE_TEXT: '文档中没有可索引的有效文本内容',
    ERR_KB_CHUNKS_EMPTY: '文档切块结果为空',
    ERR_KB_QUERY_EMPTY: '检索关键词 query 不能为空',
    ERR_KB_K_NOT_INT: '返回条数 k 必须是整数',
    ERR_KB_K_MIN: '返回条数 k 必须大于或等于 {min}',
    ERR_KB_IDS_NOT_STR_LIST: '知识库列表 kb_ids 必须是字符串列表',
    ERR_RAG_VERIFY_ANSWER_NOT_STRING: '待核查回答 answer 必须是字符串',
    ERR_RAG_VERIFY_SOURCES_NOT_LIST: '参考来源 sources 必须是列表',
    ERR_RAG_VERIFY_NSOURCES_NOT_INT: '来源数量 n_sources 必须是整数',
    ERR_RAG_VERIFY_NSOURCES_NEGATIVE: '来源数量 n_sources 不能为负数',
    ERR_MEM_LAB_QUERY_EMPTY: '记忆对比问题不能为空',
    ERR_MEM_LAB_WINNER_INVALID: '盲测投票 winner 仅支持 a、b 或 tie',
    ERR_MEM_ITEM_NOT_FOUND: '记忆条目不存在：{item_id}',
    ERR_MEM_V0_READONLY: 'V0 滑动窗口策略不存储长期记忆条目',
    ERR_MEM_PATH_INVALID: '非法的记忆文件路径',
    ERR_MEM_PATH_EMPTY: '记忆文件路径不能为空',
    ERR_MEM_CORE_BLOCK_UNKNOWN: '未知的核心记忆块：{block}',
    ERR_MEM_STRATEGY_TYPE_INVALID: '自定义策略必须是 MemoryStrategy 子类实例',
    ERR_MEM_STRATEGY_ID_INVALID: '策略 ID 须为 2–32 位小写字母、数字、下划线或短横线',
    ERR_MEM_STRATEGY_BUILTIN_PROTECTED: '内置记忆策略不可覆盖或注销：{sid}',
    ERR_MEM_STRATEGY_EXISTS: '记忆策略已存在：{sid}',
    ERR_MEM_STRATEGY_UNKNOWN: '未知的记忆策略：{sid}',
    ERR_DPAPI_WINDOWS_ONLY: 'DPAPI 凭据加密仅支持 Windows 系统',
    ERR_PROVIDER_FAILED: '模型调用失败，请检查模型配置与网络状态',
    ERR_PROVIDER_EMBED_UNSUPPORTED: '模型提供方 {provider} 不支持向量嵌入',
    ERR_PROVIDER_HTTP_ERROR: '模型上游返回错误（HTTP {status}）：{reason}',
    ERR_PROVIDER_STREAM_ERROR: '模型流式响应返回错误：{reason}',
    ERR_PROVIDER_UNKNOWN: '未知的模型提供方：{provider}',
    ERR_PROVIDER_MOCK_DELETE_FORBIDDEN: '内置模拟模型不可删除',
    ERR_PROVIDER_TASK_UNKNOWN: '未知的任务路由名称：{task}',
    ERR_PROVIDER_MODEL_NOT_FOUND: '模型不存在：{model_id}',
    ERR_PROVIDER_DISCOVER_FAILED: '未能从该接口拉取模型列表：{reason}',
    ERR_PROVIDER_URL_INVALID: 'API 地址格式无效',
    ERR_PROVIDER_URL_SCHEME_INVALID: '仅允许 http:// 或 https:// 协议的有效 API 地址',
    ERR_PROVIDER_URL_HOST_INVALID: 'API 主机名格式无效',
    ERR_PROVIDER_SSRF_METADATA: '拒绝访问云元数据或链路本地地址：{host}',
    ERR_PROVIDER_SSRF_RESERVED_IP: '拒绝访问保留、未指定或组播网段地址：{host}',
    ERR_PROVIDER_SSRF_CGNAT: '拒绝访问 CGNAT（100.64.0.0/10）保留网段地址：{host}',
    ERR_PROVIDER_SSRF_LOOPBACK: '未开启局域网/本地模型服务放行，已拦截本机回环地址：{host}',
    ERR_PROVIDER_SSRF_PRIVATE_IP: '未开启局域网/本地模型服务放行，已拦截内网或非公网地址：{host}',
    ERR_PROVIDER_SSRF_RESTRICTED_IP: '拒绝访问受限特殊网段地址：{host}',
    ERR_PROVIDER_SSRF_LAN_DOMAIN: '未开启局域网/本地模型服务放行，已拦截局域网域名：{host}',
    ERR_SSRF_REDIRECT_NO_LOCATION: 'HTTP {status} 重定向缺少 Location 头',
    ERR_SSRF_REDIRECT_BLOCKED: '重定向目标被安全策略拦截：{reason}',
    ERR_PROVIDER_LOCAL_LOCK_BG: '后台本地模型禁用锁已生效：任务 {task} 未显式路由至本地模型，已阻止唤醒本机推理端口',
    ERR_PROVIDER_LOCAL_LOCK_UNROUTED: '本地模型未被显式选为当前有效路由，已阻止自动唤醒本机推理服务',
    ERR_BUDGET_PRICE_TABLE_INVALID: '价目表 price_table 必须是键值映射对象',
    ERR_BUDGET_MODEL_CALL_LIMIT: '模型 {model} 已达今日调用次数上限（{used}/{limit} 次），将于 {rollover} 切日重置',
    ERR_BUDGET_MODEL_TOKEN_LIMIT: '模型 {model} 已达今日 Token 配额上限（{used}/{limit}），将于 {rollover} 切日重置',
    ERR_BUDGET_SUB_CALL_LIMIT: '今日包月/免费轨调用次数已达上限（{used}/{limit} 次），预算闸门已熔断，将于 {rollover} 自动重置',
    ERR_BUDGET_SUB_TOKEN_LIMIT: '今日包月/免费轨 Token 配额已达上限（{used}/{limit}），预算闸门已熔断，将于 {rollover} 自动重置',
    ERR_BUDGET_PAYG_USD_LIMIT: '今日按量轨参考开销已触达红线（${used} / ${limit} USD），预算闸门已熔断，将于 {rollover} 自动重置',
    ERR_AIRGAPPED_CLOUD_BLOCKED: '已开启纯断网模式，已阻止云端模型请求',
    ERR_AIRGAPPED_EMBED_BLOCKED: '已开启纯断网模式，已阻止云端向量请求',
    ERR_AIRGAPPED_RERANK_BLOCKED: '已开启纯断网模式，已阻止云端重排请求',
    ERR_PROVIDER_MOCK_RERANK_UNSUPPORTED: '内置模拟模型不支持独立 Rerank API',
    ERR_PROVIDER_RERANK_BASE_URL_MISSING: 'Rerank 模型未配置 API 地址（base_url）',
    ERR_PROVIDER_RERANK_REDIRECT_BLOCKED: 'Rerank 重定向被安全策略拒绝（HTTP {status}）',
    ERR_PROVIDER_RERANK_HTTP_ERROR: 'Rerank 接口返回错误（HTTP {status}）：{reason}',
    ERR_PROVIDER_RERANK_FAILED: 'Rerank 调用失败：{reason}',
    ERR_PROVIDER_RERANK_INVALID_RESPONSE: 'Rerank 接口返回格式异常',
    ERR_DPAPI_PROTECT_FAILED: 'Windows DPAPI 凭据加密失败（错误码 {winerror}）',
    ERR_DPAPI_UNPROTECT_FAILED: 'Windows DPAPI 凭据解密失败（错误码 {winerror}）',
    ERR_PROVIDER_API_KEY_MISSING: '请先粘贴 API 密钥后再查找可用模型',
    ERR_PROVIDER_DISCOVER_EMPTY: '接口连通成功，但未返回公开模型列表',
  },
  en: {
    ERR_UNKNOWN: 'An unexpected error occurred. Please try again later.',
    ERR_INTERNAL: 'Internal service error: {reason}',
    ERR_INVALID_REQUEST: 'Invalid request payload. Please verify your input.',
    ERR_INVALID_PARAM: 'Invalid parameter: {field}',
    ERR_MISSING_PARAM: 'Missing required parameter: {field}',
    ERR_OUT_OF_RANGE: 'Parameter {field} is out of range ({min}-{max}).',
    ERR_VALIDATION: 'Validation failed: {reason}',
    ERR_UNAUTHORIZED: 'Authentication failed or credentials expired. Please re-pair or check your API key.',
    ERR_FORBIDDEN: 'Operation not permitted: {target}',
    ERR_NOT_FOUND: 'Requested resource not found: {resource}',
    ERR_CONFLICT: 'Request conflicts with current state: {reason}',
    ERR_RATE_LIMITED: 'Too many requests. Please retry in {seconds} seconds.',
    ERR_QUOTA_EXCEEDED: 'Daily quota exceeded ({used} / {limit}).',
    ERR_HTTP_STATUS: 'Server returned an error (HTTP {status}).',
    ERR_NETWORK_ERROR: 'Network connection failed. Please check the local backend or network.',
    ERR_NETWORK_TIMEOUT: 'Request timed out after {seconds}s. Please check the backend service or network.',
    ERR_OFFLINE_UNCONFIGURED: 'No paired desktop or model key configured yet. Open Settings to connect or add an API key.',
    ERR_MOBILE_LOOPBACK: 'Mobile shell cannot use a loopback address. Use auto-discovery or scan the desktop pairing code.',
    ERR_AIRGAPPED_OFFLINE: 'Airgapped offline mode is active; external network requests are blocked.',
    ERR_PRIVATE_VAULT_ISOLATED: 'Private Vault content is isolated and excluded from this operation.',
    ERR_SSRF_BLOCKED: 'Target address points to a restricted network range and was blocked by security policy.',
    ERR_FILE_NOT_FOUND: 'File not found: {path}',
    ERR_FILE_TOO_LARGE: 'File size exceeds the maximum limit ({max_mb} MB).',
    ERR_UNSUPPORTED_FORMAT: 'Unsupported file or data format: {format}',
    ERR_PERMISSION_DENIED: 'Permission denied for target: {target}',
    ERR_PERMISSION_EXPIRED: 'Tool approval request expired or already resolved. Please retry.',
    ERR_STREAM_FAILED: 'Streaming response interrupted: {reason}',
    ERR_MODEL_UNAVAILABLE: 'Model provider unavailable ({provider}). Check your API key and network settings.',
    ERR_CONFIG_BOOL_NOT_INT: 'Boolean values are not allowed for integer settings.',
    ERR_CONFIG_BOOL_NOT_FLOAT: 'Boolean values are not allowed for numeric settings.',
    ERR_CONFIG_NOT_FINITE: 'Setting value must be a finite number.',
    ERR_CONFIG_EXAM_DATE_INVALID: 'Date field {field} must use YYYY-MM-DD format.',
    ERR_DB_INTEGRITY_FAILED: 'SQLite integrity check failed after migration: {detail}',
    ERR_URL_EMPTY: 'Target URL cannot be empty.',
    ERR_URL_TOO_LONG: 'Target URL exceeds the maximum allowed length.',
    ERR_URL_SCHEME_UNSUPPORTED: 'Only http and https URLs are supported.',
    ERR_URL_HOST_INVALID: 'Target URL hostname is invalid.',
    ERR_SSRF_BLOCKED_HOST: 'Security policy blocks loopback or cloud metadata host: {host}',
    ERR_SSRF_LAN_BLOCKED: 'Security policy blocks local-network hostname: {host}',
    ERR_SSRF_BLOCKED_IP: 'Security policy blocks restricted IP address: {host}',
    ERR_SSRF_DNS_EMPTY: 'DNS lookup returned no addresses (fail-closed): {host}',
    ERR_SSRF_DNS_PRIVATE: 'Target hostname resolves to a restricted private or reserved IP: {host}',
    ERR_SSRF_DNS_FAILED: 'Target hostname could not be resolved (fail-closed): {host}',
    ERR_SSRF_TOO_MANY_REDIRECTS: 'Too many redirects; request aborted for safety.',
    ERR_VAULT_YAML_UNEXPECTED_END: 'Unexpected end of YAML frontmatter.',
    ERR_VAULT_YAML_UNCLOSED_LIST: 'Unclosed list in YAML frontmatter.',
    ERR_VAULT_YAML_LIST_SYNTAX: 'Invalid list syntax in YAML frontmatter.',
    ERR_VAULT_YAML_UNCLOSED_DICT: 'Unclosed mapping in YAML frontmatter.',
    ERR_VAULT_YAML_DICT_SYNTAX: 'Invalid mapping syntax in YAML frontmatter.',
    ERR_VAULT_YAML_UNCLOSED_QUOTE: 'Unclosed quote in YAML frontmatter.',
    ERR_VAULT_FRONTMATTER_NOT_DICT: 'Frontmatter must be a key-value mapping.',
    ERR_VAULT_PATH_NOT_STRING: 'Note path must be a string.',
    ERR_VAULT_PATH_ILLEGAL_CHARS: 'Path contains illegal characters: {path}',
    ERR_VAULT_PATH_ABSOLUTE: 'Absolute paths are not allowed: {path}',
    ERR_VAULT_PATH_TRAVERSAL: 'Path cannot contain parent traversal (..): {path}',
    ERR_VAULT_PATH_HIDDEN: 'Hidden files or folders are not allowed: {path}',
    ERR_VAULT_PATH_TRAILING_CHAR: 'Path segments cannot end with a space or dot: {path}',
    ERR_VAULT_PATH_RESERVED: 'Path uses a reserved system filename: {name}',
    ERR_VAULT_PATH_EMPTY: 'Note path cannot be empty.',
    ERR_VAULT_PATH_ESCAPE: 'Path escapes the vault directory: {path}',
    ERR_VAULT_CONTENT_REQUIRED: 'Provide either content or frontmatter/body.',
    ERR_VAULT_CONTENT_NOT_STRING: 'Note content must be a string.',
    ERR_VAULT_TARGET_IS_DIR: 'Target path is a directory: {path}',
    ERR_VAULT_CHANGES_NOT_DICT: 'Frontmatter changes must be a dictionary.',
    ERR_VAULT_NOTE_NOT_FOUND: 'Note not found: {path}',
    ERR_VAULT_TEXT_NOT_STRING: 'Appended text must be a string.',
    ERR_VAULT_TARGET_EXISTS: 'Target path already exists: {path}',
    ERR_VAULT_FILE_EXISTS: 'A file with the same name already exists: {path}',
    ERR_VAULT_EMBED_EMPTY: 'Query embedding result was empty.',
    ERR_VAULT_EMBED_MISMATCH: 'Embedding batch length mismatch.',
    ERR_VAULT_CANVAS_NOT_FOUND: 'Canvas not found: {path}',
    ERR_VAULT_CANVAS_INVALID_JSON: 'Invalid canvas JSON: {reason}',
    ERR_VAULT_CANVAS_NOT_OBJECT: 'Canvas top-level value must be a JSON object.',
    ERR_VAULT_CANVAS_ARRAYS_REQUIRED: 'Canvas nodes and edges must be arrays.',
    ERR_VAULT_CANVAS_NODE_ID_INVALID: 'Each canvas node must have a non-empty string id.',
    ERR_VAULT_CANVAS_NODE_ID_DUPLICATE: 'Duplicate canvas node id: {id}',
    ERR_VAULT_CANVAS_NODE_TYPE_INVALID: 'Invalid canvas node type: {type}',
    ERR_VAULT_CANVAS_NODE_COORD_INVALID: 'Node {id} field {field} must be a number.',
    ERR_VAULT_CANVAS_FILE_MISSING: 'File node {id} is missing a file path.',
    ERR_VAULT_CANVAS_URL_MISSING: 'Link node {id} is missing a url.',
    ERR_VAULT_CANVAS_EDGE_ID_INVALID: 'Each canvas edge must have a non-empty string id.',
    ERR_VAULT_CANVAS_EDGE_ID_DUPLICATE: 'Duplicate canvas edge id: {id}',
    ERR_VAULT_CANVAS_EDGE_REF_MISSING: 'Edge {id} references a missing node.',
    ERR_VAULT_CANVAS_EDGE_SIDE_INVALID: 'Edge {id} has an invalid side: {side}',
    ERR_VAULT_TRASH_PATH_INVALID: 'Invalid trash path.',
    ERR_VAULT_TRASH_NOT_FOUND: 'Note not found in trash: {path}',
    ERR_GRAPH_CONCEPT_NAME_EMPTY: 'Concept name cannot be empty.',
    ERR_GRAPH_CONCEPT_NAME_TOO_LONG: 'Concept name is too long (max {max} characters).',
    ERR_GRAPH_SUBJECT_TOO_LONG: 'Subject name is too long (max {max} characters).',
    ERR_GRAPH_ALIASES_NOT_LIST: 'Concept aliases must be a list of strings.',
    ERR_GRAPH_CONCEPT_KIND_INVALID: 'Unknown concept kind: {kind} (allowed: {allowed}).',
    ERR_GRAPH_STATUS_INVALID: 'Unknown concept status: {status} (allowed: {allowed}).',
    ERR_GRAPH_LINK_TYPE_INVALID: 'Unknown link type: {type} (allowed: {allowed}).',
    ERR_GRAPH_NUMBER_REQUIRED: 'Field {field} must be a number.',
    ERR_GRAPH_NAN_FORBIDDEN: 'Field {field} cannot be NaN.',
    ERR_GRAPH_NOTE_PATH_INVALID: 'Invalid note path: {path}',
    ERR_GRAPH_NOTE_PATH_TRAVERSAL: 'Note path cannot contain parent traversal (..): {path}',
    ERR_GRAPH_CONCEPT_NOT_FOUND: 'Concept not found: {id}',
    ERR_GRAPH_FIELDS_NOT_DICT: 'Update fields must be an object.',
    ERR_GRAPH_FIELDS_IMMUTABLE: 'Immutable or unknown fields: {fields}',
    ERR_GRAPH_CONCEPT_DUPLICATE: 'A concept with the same name already exists in this subject.',
    ERR_GRAPH_MERGE_SELF: 'Cannot merge a concept with itself.',
    ERR_GRAPH_MERGE_NOT_FOUND: 'One or both concepts to merge do not exist.',
    ERR_GRAPH_EVENT_TYPE_INVALID: 'Unsupported behavior event type: {event_type}',
    ERR_GRAPH_LINK_SELF_OR_EMPTY: 'Link endpoints must be two distinct concepts.',
    ERR_GRAPH_LINK_ENDPOINT_MISSING: 'One or both link endpoint concepts do not exist.',
    ERR_GRAPH_LINK_NOT_FOUND: 'Concept link not found: {id}',
    ERR_GRAPH_HOPS_MIN: 'Hops must be at least {min}.',
    ERR_GRAPH_SEEDS_NOT_LIST: 'seed_ids must be a list.',
    ERR_GRAPH_K_MIN: 'Parameter k must be at least {min}.',
    ERR_GRAPH_ALPHA_RANGE: 'Parameter alpha must be strictly between 0 and 1.',
    ERR_GRAPH_WEIGHT_NEGATIVE: 'Edge weight cannot be negative.',
    ERR_GRAPH_PYRAMID_LEVEL_INVALID: 'Summary level must be 1, 2, or 3.',
    ERR_LEARN_DRAFT_KIND_INVALID: 'Unsupported draft kind: {kind}',
    ERR_LEARN_DRAFT_NOT_FOUND: 'Draft not found: {id}',
    ERR_LEARN_FSRS_RETENTION_RANGE: 'Target retention must be strictly between 0 and 1.',
    ERR_LEARN_CARD_KIND_EMPTY: 'Card kind cannot be empty.',
    ERR_LEARN_CARD_REF_EMPTY: 'Card ref_id cannot be empty.',
    ERR_LEARN_CARD_NOT_FOUND: 'Review card not found: {card_id}',
    ERR_LEARN_CARD_RATING_INVALID: 'Review rating must be an integer from 1 to 4.',
    ERR_LEARN_FIELD_NOT_STR_LIST: 'Field {field} must be a list of strings.',
    ERR_LEARN_CHANGES_NOT_OBJECT: 'Profile changes must be an object.',
    ERR_LEARN_PROFILE_UNKNOWN_FIELDS: 'Unknown profile fields: {fields}',
    ERR_LEARN_ABILITIES_NOT_DICT: 'Abilities must be a subject-to-score mapping.',
    ERR_LEARN_ABILITY_VALUE_INVALID: 'Invalid ability score for {subject}: {value}',
    ERR_LEARN_PREFS_NOT_OBJECT: 'Preferences must be an object.',
    ERR_LEARN_PREF_UNKNOWN: 'Unknown preference key: {key}',
    ERR_LEARN_PREF_VALUE_INVALID: 'Invalid value for preference {key} (allowed: {allowed}).',
    ERR_LEARN_DAILY_MINUTES_NOT_INT: 'daily_minutes must be an integer.',
    ERR_LEARN_DAILY_MINUTES_RANGE: 'daily_minutes must be between {min} and {max}.',
    ERR_LEARN_STRATEGY_UNKNOWN: 'Unknown teaching strategy: {strategy}',
    ERR_LEARN_REWARD_INVALID: 'Strategy reward must be a number between 0 and 1.',
    ERR_LEARN_REWARD_RANGE: 'Strategy reward must be within [0, 1].',
    ERR_LEARN_SIGNAL_UNKNOWN: 'Unknown learning signal: {kind} (allowed: {allowed}).',
    ERR_LEARN_SIGNAL_VALUE_INVALID: 'Signal value must be a number between 0 and 1.',
    ERR_LEARN_HABIT_ACTION_INVALID: 'Habit action must be either upsert or disable.',
    ERR_LEARN_HABIT_TEXT_EMPTY: 'Habit rule text cannot be empty.',
    ERR_LEARN_SET_NAME_EMPTY: 'Question set name cannot be empty.',
    ERR_LEARN_SET_NOT_FOUND: 'Question set not found: {set_id}',
    ERR_LEARN_FIELD_NOT_LIST: 'Field {field} must be a list.',
    ERR_LEARN_QUESTION_FIELD_UNKNOWN: 'Unknown question field: {field}',
    ERR_LEARN_QUESTION_STEM_EMPTY: 'Question stem cannot be empty.',
    ERR_LEARN_QUESTION_TYPE_INVALID: 'Invalid question type (allowed: {allowed}).',
    ERR_LEARN_DIFFICULTY_INVALID: 'Difficulty must be a number between 0 and 1.',
    ERR_LEARN_QUESTION_NOT_FOUND: 'Question not found: {question_id}',
    ERR_LEARN_FIELDS_NOT_OBJECT: 'Update fields must be an object.',
    ERR_LEARN_JSON_PARSE_FAILED: 'Failed to parse JSON: {reason}',
    ERR_LEARN_JSON_FORMAT_INVALID: 'JSON must be a question array or an object with a questions array.',
    ERR_LEARN_CSV_STEM_MISSING: 'CSV file must have headers including a stem column.',
    ERR_LEARN_IMPORT_FMT_INVALID: 'Import format must be markdown, json, or csv.',
    ERR_LEARN_IMPORT_TOO_LARGE: 'Import payload exceeds the {max_mb} MB limit.',
    ERR_LEARN_CONCEPT_EMPTY: 'Concept cannot be empty.',
    ERR_LEARN_COUNT_RANGE: 'Question count n must be between {min} and {max}.',
    ERR_LEARN_ANSWER_TOO_LONG: 'Answer exceeds maximum length ({max} characters).',
    ERR_LEARN_CAUSE_INVALID: 'Invalid mistake cause (allowed: {allowed}).',
    ERR_LEARN_CONCEPT_IDS_NOT_LIST: 'concept_ids must be a list.',
    ERR_LEARN_BANK_NOT_FOUND: 'Question bank not found: {bank_id}',
    ERR_LEARN_DATE_FORMAT_INVALID: 'Date must use YYYY-MM-DD format.',
    ERR_LEARN_GOAL_FIELD_UNKNOWN: 'Unknown goal field: {field}',
    ERR_LEARN_GOAL_TITLE_EMPTY: 'Goal title cannot be empty.',
    ERR_LEARN_CONCEPTS_NOT_LIST: 'Goal concepts must be a list.',
    ERR_LEARN_GOAL_NOT_FOUND: 'Goal not found: {goal_id}',
    ERR_LEARN_PARKING_NAME_EMPTY: 'Parking item name cannot be empty.',
    ERR_LEARN_PARKING_NOT_FOUND: 'Parking item not found: {parking_id}',
    ERR_LEARN_PREREQ_EMPTY: 'Prerequisite concept cannot be empty.',
    ERR_LEARN_PLAN_TARGET_REQUIRED: 'Plan adjustment action {action} requires a target.',
    ERR_LEARN_PLAN_MINUTES_REQUIRED: 'set_budget action requires minutes.',
    ERR_LEARN_PLAN_ACTION_UNSUPPORTED: 'Unsupported plan adjustment action: {action}',
    ERR_LEARN_BLOCK_INDEX_NOT_INT: 'Plan block index must be an integer.',
    ERR_LEARN_BLOCK_INDEX_OUT_OF_RANGE: 'Plan block index is out of range (total blocks: {total}).',
    ERR_LEARN_MONTH_INVALID: 'Month must be between 01 and 12.',
    ERR_STORE_PACK_NOT_FOUND: 'Content pack not found: {pack_id}',
    ERR_STORE_PACK_NOT_INSTALLED: 'Content pack is not installed: {pack_id}',
    ERR_STORE_TARGET_NOT_FOUND: 'Pack or question set not found: {pack_id}',
    ERR_STORE_EXTERNAL_LINK_ONLY: 'This source is external link-only and cannot be cached or downloaded due to license terms.',
    ERR_STORE_SEED_QUIZ_EMPTY: 'Local seed quiz pack is missing or empty: {pack_id}',
    ERR_STORE_SEED_DIR_MISSING: 'Local seed material directory is missing: {pack_id}',
    ERR_STORE_BUILTIN_BANK_NOT_FOUND: 'Built-in question bank not found.',
    ERR_STORE_BUILTIN_KB_NOT_FOUND: 'Built-in knowledge base not found.',
    ERR_STORE_REMOTE_URL_MISSING: 'Remote pack has no configured download URL.',
    ERR_STORE_SHA256_MISMATCH: 'SHA-256 checksum mismatch for pack "{title}" (expected {expected}..., got {actual}...). Import aborted.',
    ERR_STORE_REMOTE_FETCH_FAILED: 'Failed to fetch remote pack "{title}": {reason}. Check your network/proxy or use a built-in offline pack.',
    ERR_STORE_PACK_TEXT_EMPTY: 'This content pack contains no importable text.',
    ERR_STORE_SELECT_NO_MATCH: 'No questions matched the current filters. Relax subject, difficulty, or question type filters.',
    ERR_STORE_IMPORT_EMPTY: 'Import content cannot be empty. Paste or select a valid JSON, Markdown, or CSV file.',
    ERR_STORE_QUESTION_IMPORT_FAILED: 'Question import failed: {reason}',
    ERR_STORE_FILES_REQUIRED: 'Select at least one material file to import.',
    ERR_STORE_DOC_IMPORT_FAILED: 'Document import failed: {reason}',
    ERR_STORE_TRANSLATE_EMPTY: 'No translatable questions or materials found.',
    ERR_BUDGET_AUX_CALL_LIMIT: 'Daily auxiliary AI call limit reached ({used}/{limit}). Resets automatically at {rollover_hour}.',
    ERR_EXTRACT_FAILED: 'Public content extraction failed.',
    ERR_EXTRACT_AUTH_BYPASS_FORBIDDEN: 'Only compliant no_auth_bypass=True public extractor plugins can be registered.',
    ERR_EXTRACT_PLUGIN_NOT_CALLABLE: 'Extractor plugin handler must be callable.',
    ERR_EXTRACT_PLUGIN_NOT_FOUND: 'Public extractor plugin not found: {plugin_id}',
    ERR_EXTRACT_ACCESS_RESTRICTED: 'Page returned HTTP {status} (login, paywall, or access restriction). Only public no-login educational pages are supported.',
    ERR_EXTRACT_LOGIN_WALL_BLOCKED: 'Login form, CAPTCHA, or paywall detected. Extraction aborted by compliance policy.',
    ERR_EXTRACT_URL_EMPTY: 'Enter a public educational web URL (http:// or https://).',
    ERR_EXTRACT_URL_INVALID: 'Invalid web URL format.',
    ERR_EXTRACT_URL_CREDENTIALS_FORBIDDEN: 'Credentials in public web URLs are forbidden. Only no-login public pages are supported.',
    ERR_EXTRACT_WEB_UNREACHABLE: 'Unable to reach public web page: {reason}',
    ERR_EXTRACT_WEB_TOO_LARGE: 'Public web response exceeds the {max_mb} MB limit.',
    ERR_EXTRACT_WEB_HTTP_ERROR: 'Public web page returned HTTP {status}.',
    ERR_EXTRACT_WEB_NO_ITEMS: 'No extractable questions or study content found on this public web page.',
    ERR_EXTRACT_PDF_EMPTY: 'PDF file content is empty.',
    ERR_EXTRACT_PDF_TOO_LARGE: 'PDF file exceeds the {max_mb} MB limit.',
    ERR_EXTRACT_PDF_PARSE_FAILED: 'Failed to parse public PDF: {reason}',
    ERR_EXTRACT_PDF_NO_TEXT: 'No extractable text found in this PDF (scanned PDFs require OCR first).',
    ERR_EXTRACT_PDF_NO_ITEMS: 'No extractable questions identified in this public PDF.',
    ERR_KB_CATALOG_NOT_FOUND: 'Knowledge base catalog entry not found: {catalog_id}',
    ERR_INGEST_PYPDF_MISSING: 'pypdf is not installed; cannot parse PDF files.',
    ERR_INGEST_PDF_ENCRYPTED: 'PDF is encrypted. Decrypt it before importing.',
    ERR_INGEST_PDF_PARSE_FAILED: 'PDF parsing failed: {reason}',
    ERR_INGEST_DOCX_INVALID_ZIP: 'Invalid DOCX file (cannot open as ZIP archive).',
    ERR_INGEST_DOCX_MISSING_XML: 'Invalid DOCX file (missing word/document.xml).',
    ERR_INGEST_DOCX_TOO_LARGE: 'Decompressed DOCX content exceeds the safety limit.',
    ERR_INGEST_DOCX_PARSE_FAILED: 'DOCX parsing failed: {reason}',
    ERR_INGEST_JSON_PARSE_FAILED: 'JSON parsing failed: {reason}',
    ERR_INGEST_DATA_NOT_BYTES: 'File payload data must be bytes.',
    ERR_INGEST_FORMAT_UNSUPPORTED: 'Unsupported file format: {ext} (supported: {supported}).',
    ERR_KB_CHUNK_SIZE_NOT_INT: 'chunk_size must be an integer.',
    ERR_KB_CHUNK_SIZE_RANGE: 'chunk_size must be between {min} and {max}.',
    ERR_KB_NAME_NOT_STRING: 'Knowledge base name must be a string.',
    ERR_KB_NAME_EMPTY: 'Knowledge base name cannot be empty.',
    ERR_KB_NAME_TOO_LONG: 'Knowledge base name is too long (max {max} characters).',
    ERR_KB_FIELDS_NOT_DICT: 'Update fields must be a dictionary.',
    ERR_KB_NOT_FOUND: 'Knowledge base not found: {kb_id}',
    ERR_KB_META_NOT_DICT: 'Knowledge base metadata must be a dictionary.',
    ERR_KB_TEXT_NOT_STRING: 'Document text must be a string.',
    ERR_KB_INPUT_REQUIRED: 'Provide either document text or both filename and bytes data.',
    ERR_KB_NO_INDEXABLE_TEXT: 'Document contains no indexable text.',
    ERR_KB_CHUNKS_EMPTY: 'Document chunking produced no chunks.',
    ERR_KB_QUERY_EMPTY: 'Search query cannot be empty.',
    ERR_KB_K_NOT_INT: 'Result limit k must be an integer.',
    ERR_KB_K_MIN: 'Result limit k must be at least {min}.',
    ERR_KB_IDS_NOT_STR_LIST: 'kb_ids must be a list of strings.',
    ERR_RAG_VERIFY_ANSWER_NOT_STRING: 'Answer to verify must be a string.',
    ERR_RAG_VERIFY_SOURCES_NOT_LIST: 'Sources must be a list.',
    ERR_RAG_VERIFY_NSOURCES_NOT_INT: 'n_sources must be an integer.',
    ERR_RAG_VERIFY_NSOURCES_NEGATIVE: 'n_sources cannot be negative.',
    ERR_MEM_LAB_QUERY_EMPTY: 'Comparison question cannot be empty.',
    ERR_MEM_LAB_WINNER_INVALID: 'Vote winner must be a, b, or tie.',
    ERR_MEM_ITEM_NOT_FOUND: 'Memory item not found: {item_id}',
    ERR_MEM_V0_READONLY: 'V0 sliding window strategy does not store long-term memory items.',
    ERR_MEM_PATH_INVALID: 'Invalid memory file path.',
    ERR_MEM_PATH_EMPTY: 'Memory file path cannot be empty.',
    ERR_MEM_CORE_BLOCK_UNKNOWN: 'Unknown core memory block: {block}',
    ERR_MEM_STRATEGY_TYPE_INVALID: 'Strategy must be an instance of MemoryStrategy.',
    ERR_MEM_STRATEGY_ID_INVALID: 'Strategy id must be 2-32 lowercase letters, digits, underscores, or hyphens.',
    ERR_MEM_STRATEGY_BUILTIN_PROTECTED: 'Built-in memory strategy cannot be overwritten or removed: {sid}',
    ERR_MEM_STRATEGY_EXISTS: 'Memory strategy already exists: {sid}',
    ERR_MEM_STRATEGY_UNKNOWN: 'Unknown memory strategy: {sid}',
    ERR_DPAPI_WINDOWS_ONLY: 'DPAPI credential encryption is only supported on Windows.',
    ERR_PROVIDER_FAILED: 'Model call failed. Please check provider configuration and network.',
    ERR_PROVIDER_EMBED_UNSUPPORTED: 'Provider {provider} does not support embeddings.',
    ERR_PROVIDER_HTTP_ERROR: 'Model upstream returned HTTP {status}: {reason}',
    ERR_PROVIDER_STREAM_ERROR: 'Model stream returned an error: {reason}',
    ERR_PROVIDER_UNKNOWN: 'Unknown model provider: {provider}',
    ERR_PROVIDER_MOCK_DELETE_FORBIDDEN: 'The built-in mock model cannot be deleted.',
    ERR_PROVIDER_TASK_UNKNOWN: 'Unknown task route: {task}',
    ERR_PROVIDER_MODEL_NOT_FOUND: 'Model not found: {model_id}',
    ERR_PROVIDER_DISCOVER_FAILED: 'Failed to discover models from endpoint: {reason}',
    ERR_PROVIDER_URL_INVALID: 'Invalid API URL format.',
    ERR_PROVIDER_URL_SCHEME_INVALID: 'Only http:// and https:// API URLs are allowed.',
    ERR_PROVIDER_URL_HOST_INVALID: 'Invalid API hostname.',
    ERR_PROVIDER_SSRF_METADATA: 'Access to cloud metadata or link-local address is blocked: {host}',
    ERR_PROVIDER_SSRF_RESERVED_IP: 'Access to reserved, unspecified, or multicast IP range is blocked: {host}',
    ERR_PROVIDER_SSRF_CGNAT: 'Access to CGNAT (100.64.0.0/10) address is blocked: {host}',
    ERR_PROVIDER_SSRF_LOOPBACK: 'Loopback address blocked because LAN/local service access is disabled: {host}',
    ERR_PROVIDER_SSRF_PRIVATE_IP: 'Private or non-public IP blocked because LAN/local service access is disabled: {host}',
    ERR_PROVIDER_SSRF_RESTRICTED_IP: 'Access to restricted IP range is blocked: {host}',
    ERR_PROVIDER_SSRF_LAN_DOMAIN: 'LAN hostname blocked because LAN/local service access is disabled: {host}',
    ERR_SSRF_REDIRECT_NO_LOCATION: 'HTTP {status} redirect is missing a Location header.',
    ERR_SSRF_REDIRECT_BLOCKED: 'Redirect target was blocked by security policy: {reason}',
    ERR_PROVIDER_LOCAL_LOCK_BG: 'Background local-model lock active: task {task} is not explicitly routed to a local model.',
    ERR_PROVIDER_LOCAL_LOCK_UNROUTED: 'Local model is not explicitly selected for the active route; automatic wakeup blocked.',
    ERR_BUDGET_PRICE_TABLE_INVALID: 'price_table must be a key-value mapping object.',
    ERR_BUDGET_MODEL_CALL_LIMIT: 'Model {model} reached its daily call limit ({used}/{limit}); resets at {rollover}.',
    ERR_BUDGET_MODEL_TOKEN_LIMIT: 'Model {model} reached its daily token quota ({used}/{limit}); resets at {rollover}.',
    ERR_BUDGET_SUB_CALL_LIMIT: 'Daily subscription/free call quota reached ({used}/{limit}); circuit breaker resets at {rollover}.',
    ERR_BUDGET_SUB_TOKEN_LIMIT: 'Daily subscription/free token quota reached ({used}/{limit}); circuit breaker resets at {rollover}.',
    ERR_BUDGET_PAYG_USD_LIMIT: 'Daily PAYG spend limit reached (${used} / ${limit} USD); circuit breaker resets at {rollover}.',
    ERR_AIRGAPPED_CLOUD_BLOCKED: 'Airgapped offline mode is active; cloud model requests are blocked.',
    ERR_AIRGAPPED_EMBED_BLOCKED: 'Airgapped offline mode is active; cloud embedding requests are blocked.',
    ERR_AIRGAPPED_RERANK_BLOCKED: 'Airgapped offline mode is active; cloud rerank requests are blocked.',
    ERR_PROVIDER_MOCK_RERANK_UNSUPPORTED: 'The mock model does not support standalone Rerank API calls.',
    ERR_PROVIDER_RERANK_BASE_URL_MISSING: 'Rerank model is missing base_url configuration.',
    ERR_PROVIDER_RERANK_REDIRECT_BLOCKED: 'Rerank redirect blocked by security policy (HTTP {status}).',
    ERR_PROVIDER_RERANK_HTTP_ERROR: 'Rerank endpoint returned HTTP {status}: {reason}',
    ERR_PROVIDER_RERANK_FAILED: 'Rerank request failed: {reason}',
    ERR_PROVIDER_RERANK_INVALID_RESPONSE: 'Rerank endpoint returned an unexpected response format.',
    ERR_DPAPI_PROTECT_FAILED: 'Windows DPAPI credential encryption failed (error {winerror}).',
    ERR_DPAPI_UNPROTECT_FAILED: 'Windows DPAPI credential decryption failed (error {winerror}).',
    ERR_PROVIDER_API_KEY_MISSING: 'Please paste an API key before discovering available models.',
    ERR_PROVIDER_DISCOVER_EMPTY: 'Endpoint connected, but returned no public model list.',
  },
};

export function normalizeErrorLang(raw) {
  const s = String(raw || '').trim().toLowerCase();
  if (s.startsWith('en') || s.startsWith('ja') || s === 'jp') return 'en';
  return 'zh-CN';
}

export function interpolateMessage(template, params = {}) {
  if (template === null || template === undefined) return '';
  const str = String(template);
  if (!params || typeof params !== 'object') return str;
  return str.replace(/\{([A-Za-z0-9_.-]+)\}/g, (match, key) => {
    if (Object.prototype.hasOwnProperty.call(params, key) && params[key] !== undefined && params[key] !== null) {
      return String(params[key]);
    }
    return match;
  });
}

export function formatErrorCode(errorCode, params = {}, lang = 'zh-CN', fallback = '', _depth = 0) {
  const code = String(errorCode || '').trim();
  if (!code) return String(fallback || '');
  const normLang = normalizeErrorLang(lang);
  const dict = ERROR_MESSAGES[normLang] || ERROR_MESSAGES['zh-CN'];
  const template = dict[code] ?? ERROR_MESSAGES.en[code] ?? ERROR_MESSAGES['zh-CN'][code];
  if (template !== undefined) {
    let resolvedParams = params;
    if (_depth < 2 && params && typeof params === 'object') {
      let cloned = null;
      for (const [k, v] of Object.entries(params)) {
        if (typeof v === 'string' && /^ERR_[A-Z0-9_]+$/.test(v) && v !== code && _hasKnownErrorCode(v, normLang)) {
          if (!cloned) cloned = { ...params };
          cloned[k] = _stripUnresolvedPlaceholders(formatErrorCode(v, params, normLang, v, _depth + 1));
        }
      }
      if (cloned) resolvedParams = cloned;
    }
    return interpolateMessage(template, resolvedParams);
  }
  return String(fallback || code);
}

function _hasKnownErrorCode(code, lang = 'zh-CN') {
  if (!code) return false;
  const dict = ERROR_MESSAGES[normalizeErrorLang(lang)] || ERROR_MESSAGES['zh-CN'];
  return (
    Object.prototype.hasOwnProperty.call(dict, code) ||
    Object.prototype.hasOwnProperty.call(ERROR_MESSAGES.en, code) ||
    Object.prototype.hasOwnProperty.call(ERROR_MESSAGES['zh-CN'], code)
  );
}

function _stripUnresolvedPlaceholders(rendered) {
  return String(rendered || '')
    .replace(/\s*[:：]\s*\{[A-Za-z0-9_.-]+\}\s*$/g, '')
    .replace(/\s*\(\{[A-Za-z0-9_.-]+\}\)/g, '')
    .replace(/\s*（\{[A-Za-z0-9_.-]+\}）/g, '')
    .replace(/\{[A-Za-z0-9_.-]+\}/g, '')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

function _tryTranslateRawCodeString(raw, lang = 'zh-CN', extraParams = {}) {
  if (typeof raw !== 'string') return '';
  let s = raw.trim();
  if (!s) return '';
  if (s.startsWith('Value error, ')) s = s.slice('Value error, '.length).trim();
  if (_hasKnownErrorCode(s, lang)) {
    const rendered = formatErrorCode(s, extraParams, lang, s);
    return _stripUnresolvedPlaceholders(rendered);
  }
  const colonIdx = s.indexOf(':');
  if (colonIdx > 3) {
    const cand = s.slice(0, colonIdx).trim();
    const rest = s.slice(colonIdx + 1).trim();
    if (/^ERR_[A-Z0-9_]+$/.test(cand) && _hasKnownErrorCode(cand, lang)) {
      const dict = ERROR_MESSAGES[normalizeErrorLang(lang)] || ERROR_MESSAGES['zh-CN'];
      const tpl = dict[cand] ?? ERROR_MESSAGES.en[cand] ?? ERROR_MESSAGES['zh-CN'][cand];
      const merged = { ...extraParams, reason: rest };
      const phs = typeof tpl === 'string' ? [...new Set([...tpl.matchAll(/\{([A-Za-z0-9_.-]+)\}/g)].map((m) => m[1]))] : [];
      if (phs.length === 1 && !Object.prototype.hasOwnProperty.call(merged, phs[0])) {
        merged[phs[0]] = rest;
      }
      const rendered = formatErrorCode(cand, merged, lang, s);
      return _stripUnresolvedPlaceholders(rendered);
    }
  }
  return '';
}

function _formatPydanticErrorList(items, lang = 'zh-CN') {
  if (!Array.isArray(items) || !items.length) return '';
  const normLang = normalizeErrorLang(lang);
  const first = items[0] || {};
  const locArr = Array.isArray(first.loc)
    ? first.loc.filter((seg) => seg !== 'body' && seg !== 'query' && seg !== 'path')
    : [];
  const field = locArr.length ? String(locArr[locArr.length - 1]) : '';
  const msg = String(first.msg || '').trim();
  const type = String(first.type || '').trim();
  const ctx = first.ctx && typeof first.ctx === 'object' ? first.ctx : {};

  const fromCode = _tryTranslateRawCodeString(msg, normLang, { field, ...ctx });
  if (fromCode) return fromCode;

  if (type === 'less_than_equal' && ctx.le !== undefined) {
    return normLang === 'en'
      ? `Parameter ${field || 'value'} must be <= ${ctx.le}.`
      : `参数 ${field || '数值'} 不能大于 ${ctx.le}`;
  }
  if (type === 'greater_than_equal' && ctx.ge !== undefined) {
    return normLang === 'en'
      ? `Parameter ${field || 'value'} must be >= ${ctx.ge}.`
      : `参数 ${field || '数值'} 不能小于 ${ctx.ge}`;
  }
  if (type === 'missing' && field) {
    return formatErrorCode('ERR_MISSING_PARAM', { field }, normLang);
  }
  if (field && msg) return `${field}: ${msg}`;
  return msg || formatErrorCode('ERR_INVALID_REQUEST', {}, normLang);
}

export function formatApiError(errOrPayload, lang = 'zh-CN') {
  if (errOrPayload === null || errOrPayload === undefined) return '';
  if (typeof errOrPayload === 'string') {
    return _tryTranslateRawCodeString(errOrPayload, lang) || errOrPayload;
  }
  if (typeof errOrPayload !== 'object') return String(errOrPayload);

  const code = String(
    errOrPayload.error_code ||
      errOrPayload.errorCode ||
      errOrPayload.notice_code ||
      errOrPayload.noticeCode ||
      ''
  ).trim();
  const params =
    errOrPayload.params && typeof errOrPayload.params === 'object' ? errOrPayload.params : {};
  const rawDetail = errOrPayload.detail;
  const fallback =
    (typeof rawDetail === 'string' ? rawDetail : '') ||
    errOrPayload.message ||
    errOrPayload.reason ||
    errOrPayload.error ||
    '';

  if (code && _hasKnownErrorCode(code, lang)) {
    return formatErrorCode(code, params, lang, fallback);
  }
  if (Array.isArray(rawDetail)) {
    const formattedList = _formatPydanticErrorList(rawDetail, lang);
    if (formattedList) return formattedList;
  }
  if (typeof fallback === 'string' && fallback.trim()) {
    const translated = _tryTranslateRawCodeString(fallback, lang, params);
    if (translated) return translated;
  }
  return String(fallback || code || '');
}
