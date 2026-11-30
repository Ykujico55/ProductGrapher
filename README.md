# ProductGrapher

把本地 Python 仓库画成可逐层展开的架构图：静态分析给出模块、类、方法和调用关系；可选地用本地或云端模型为这些符号写业务讲解，并把每条讲解绑定到源码行。图和讲解都固化在同一份源码快照上，可以离线打开、逐行核对。

包名与命令行仍是 `how2trust`。

## 运行

需要 Python 3.10 及以上。

```powershell
python -m how2trust serve "D:\projects\my-app" --open
python -m how2trust serve how2trust --port 0
```

服务只监听本机，默认 `http://127.0.0.1:8765/`；`--port 0` 自动分配。Windows 上可把仓库目录拖到 `How2Trust.cmd`。`python -m pip install .` 之后可用 `how2trust` 代替 `python -m how2trust`，`--help` 列出全部子命令。每次启动重新分析当前源码。

## 视图

- **整仓结构**：按目录展开生产代码、测试与示例。
- **生产业务**：按业务职责归并生产代码，可整仓生成，也可只解释圈选范围。
- **模块协作**：按模块汇总已解析的调用，点箭头看每个调用位置、所在分支和提前退出。
- **方法调用链**：展开多层调用，区分仓内目标、内置、标准库、外部依赖和未解析表达式。
- **类关系图**：继承与可解析的实例属性关联。
- **执行顺序**：按 Python 求值顺序列出函数步骤，标出条件、循环、异常和返回；业务图上还能按入口看「业务顺序」。

批注与问答存放在本机 SQLite（默认 `%LOCALAPPDATA%\how2trust\discussions.sqlite3`，可用 `--db` 指定），记录绑定源码快照。

## 产品层级

不配置也能分析：入口来自 FastAPI、Flask、Click、argparse 和脚本声明，其余按目录列出源码模块。要按业务命名，在被分析仓库根目录放一份 UTF-8 的 `how2trust.ini`：

```ini
[project]
name = 订单工作台

[group:交易服务/订单管理/取消订单]
entries = shop/api.py::cancel_order

[group:交易服务/订单存储]
files = shop/storage.py
```

分组名里的 `/` 划分层级；未匹配的选择器写入分析记录；同一元素被分到两个组会报冲突。

## 模型（可选）

```json
{
  "providers": {
    "本地": {"protocol":"openai","base_url":"http://127.0.0.1:11434/v1","model":"LOCAL_MODEL"},
    "云端": {"protocol":"openai","base_url":"https://api.deepseek.com","model":"CLOUD_MODEL","api_key_env":"DEEPSEEK_API_KEY"}
  },
  "default": "本地",
  "stages": {"semantics":"本地","chat":"云端"}
}
```

`openai` 是 Chat Completions 兼容协议，`anthropic` 是 Messages。基础 URL 截止在 `/chat/completions` 或 `/messages` 之前。可选字段还有 `timeout`、`max_tokens`、`json_mode`；密钥只写环境变量名。

```powershell
python -m how2trust export <仓库> --llm-config providers.json --with-semantics --semantics guide.json -o map.html
```

`--requirements` 可提供团队术语；已有同快照的讲解时用 `--semantics guide.json` 离线重放，不再请求模型。环境变量：`HOW2TRUST_LLM_CONFIG`、`HOW2TRUST_BASE_URL`、`HOW2TRUST_MODEL`、`HOW2TRUST_API_KEY`。命令行选项与配置文件优先于工作台「模型设置」保存的 `%LOCALAPPDATA%\how2trust\workbench-models.json`。

## 导出、缓存与复现

```powershell
python -m how2trust export how2trust -o map.html --json map.json
```

导出的 HTML 是单文件，内含界面、图、已索引源码和分组配置，可离线打开。`--select` 只导出选区（文件、`文件.py::符号` 或图元素 ID），`--include-neighbors` 补入一跳调用。

同一版本的工具与 Python、相同的已索引文件，生成的图 JSON 与 HTML 逐字节一致；带讲解的导出还需同一份讲解文件。

再次生成时按目录和源码顺序把生产代码切成批次，每批先记录自身源码的 SHA-256，再补入调用方与被调方的上下文；只有完整请求输入相同的批次才复用已校验的结果。模型、需求或提示版本变化会使缓存失效。

## 核对旧图

```powershell
python -m how2trust check-evidence <仓库> --previous 旧图.html --json 报告.json
```

逐条比较旧总览引用的源码和已解析调用目标，标出仍匹配、位置移动、实现变化、旧证据缺失和需要人工定位。它比较证据，不重判结论是否成立。

## 分析边界

识别模块、类、函数、方法、可解析的单继承链、实例属性、构造调用（指向 `__init__`）、装饰器应用、推导式内的调用、迭代协议、`raise` 异常类、返回实例的工厂和字面量 `getattr`。漏掉的显式调用由随包的 PyCG 按「仓内唯一候选」补足。

字典取值后按下标调用、lambda 体、多继承与 `super()`、返回包装函数的装饰器仍不解析；这些调用进入「分析记录」，不会静默丢掉。分析只读索引范围内的文件，不执行仓库代码；除 Python 外还收录 JS/TS、CSS、HTML、Markdown、JSON、TOML、YAML、INI 作为引用材料，语法错误记录文件与行号。

## 测试

```powershell
python -m unittest discover -s tests -v
```

## 另见

交付审阅（`review`、`draft`）见 [docs/交付审阅.md](docs/交付审阅.md)；评测记录见 [docs/首轮源码架构评测.md](docs/首轮源码架构评测.md)，增量缓存实测见 [docs/代码分块与增量缓存教程.md](docs/代码分块与增量缓存教程.md)。
