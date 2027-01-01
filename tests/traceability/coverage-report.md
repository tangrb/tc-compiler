# TC-Compiler 0.0.54 Structural Coverage Matrix

> Generated from the 0.0.54 standard, 0.0.46 design and baseline test plan.
> **Every row starts as `uncovered`; a row becomes `covered` only when it
> carries at least one `case_ids` entry.** Coverage comes from the named
> stage tables; missing coverage remains explicit (test plan §3.6/§7.5).

- Language version: `0.0.54`
- Spec: docs/standards/TC语言及编译器标准-0.0.54.md §13.3; §13.5.1; docs/plans/TC开发计划-0.0.54.md §6/§7
- Rows: **700** total, **19** uncovered, **681** covered, **0** N/A

## Summary by category

| Category | Items | Slots | Covered | Uncovered | N/A |
|---|---:|---:|---:|---:|---:|
| Standard chapter (`chapter`) | 16 | 32 | 30 | 2 | 0 |
| Diagnostic code (`code`) | 95 | 404 | 388 | 16 | 0 |
| Opcode (`opcode`) | 63 | 155 | 155 | 0 | 0 |
| Design §12 item (`design12`) | 15 | 30 | 30 | 0 | 0 |
| First-diagnostic rule (§13.2) (`first_diag_rule`) | 12 | 12 | 11 | 1 | 0 |
| Same-position code priority (`same_site_priority`) | 5 | 5 | 5 | 0 | 0 |
| 32/64 flip (`flip32_64`) | 17 | 34 | 34 | 0 | 0 |
| Annotation (`annotation`) | 16 | 18 | 18 | 0 | 0 |
| Device policy (`device_policy`) | 4 | 4 | 4 | 0 | 0 |
| I/O source state (`io_source_state`) | 4 | 4 | 4 | 0 | 0 |
| Exit strategy (`exit_strategy`) | 2 | 2 | 2 | 0 | 0 |
| **Total** | **249** | **700** | **681** | **19** | **0** |

## Coverage rows

### Standard chapter (`chapter`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `chapter:§0:positive` | §0 设计原则与约定 | positive | **covered** | TC-TOOL-SEM-0009, TC-TOOL-SEM-0010 | test plan §3.6/§8.1 |
| `chapter:§0:negative` | §0 设计原则与约定 | negative | **covered** | TC-SEM-CONV-0003, TC-SEM-LAYOUT-0001 | test plan §3.6/§8.1 |
| `chapter:§1:positive` | §1 概述与抽象机 | positive | **covered** | TC-RT-INT-0001, TC-RT-INT-0003, TC-RT-MEM-0001 | test plan §3.6/§8.1 |
| `chapter:§1:negative` | §1 概述与抽象机 | negative | **covered** | TC-RT-INT-0004, TC-RT-CTRL-0002 | test plan §3.6/§8.1 |
| `chapter:§2:positive` | §2 词法 | positive | **covered** | TC-TOOL-SYN-0004, TC-TOOL-SYN-0005 | test plan §3.6/§8.1 |
| `chapter:§2:negative` | §2 词法 | negative | **covered** | TC-LEX-SYN-0001, TC-LEX-SYN-0025 | test plan §3.6/§8.1 |
| `chapter:§3:positive` | §3 类型系统 | positive | **covered** | TC-TOOL-SEM-0001, TC-TOOL-SEM-0002, TC-TOOL-CT-CONV-0001, TC-TOOL-CT-LIT-0001, TC-TOOL-CT-OPS-0001, TC-TOOL-CT-XMOD-0001 | test plan §3.6/§8.1 |
| `chapter:§3:negative` | §3 类型系统 | negative | **covered** | TC-SEM-TYPE-0001, TC-SEM-TYPE-0004, TC-CT-CAST-0001, TC-CT-FORM-0009, TC-CT-WIDTH-0003 | test plan §3.6/§8.1 |
| `chapter:§4:positive` | §4 程序结构、模块与声明 | positive | **covered** | TC-TOOL-SEM-0006, TC-TOOL-SEM-0007, TC-TOOL-CT-REF-0001, TC-TOOL-CT-CHAIN-0001, TC-TOOL-CT-STATIC-0001 | test plan §3.6/§8.1 |
| `chapter:§4:negative` | §4 程序结构、模块与声明 | negative | **covered** | TC-IMP-0001, TC-IMP-0003, TC-CT-ORDER-0003, TC-CT-ORDER-0006, TC-CT-ORDER-0007, TC-CT-STATIC-0001 | test plan §3.6/§8.1 |
| `chapter:§5:positive` | §5 存储对象、作用域与确定初始化 | positive | **covered** | TC-TOOL-SEM-0001, TC-TOOL-SEM-0008, TC-TOOL-SEM-0101, TC-TOOL-SEM-0102 | test plan §3.6/§8.1 |
| `chapter:§5:negative` | §5 存储对象、作用域与确定初始化 | negative | **covered** | TC-SEM-NAME-0001, TC-SEM-NAME-0003, TC-SEM-DI-0001, TC-SEM-DI-0002, TC-SEM-DI-0003 | test plan §3.6/§8.1 |
| `chapter:§6:positive` | §6 指令集 | positive | **covered** | TC-TOOL-SEM-0002, TC-TOOL-SEM-0004, TC-TOOL-SEM-0106, TC-TOOL-SEM-0112 | test plan §3.6/§8.1 |
| `chapter:§6:negative` | §6 指令集 | negative | **covered** | TC-SEM-OP-0001, TC-SEM-OP-0004, TC-SEM-MODE-0001, TC-SEM-CFG-0010, TC-SEM-CALL-0112 | test plan §3.6/§8.1 |
| `chapter:§7:positive` | §7 内联汇编 | positive | **uncovered** | — | test plan §3.6/§8.1 |
| `chapter:§7:negative` | §7 内联汇编 | negative | **uncovered** | — | test plan §3.6/§8.1 |
| `chapter:§8:positive` | §8 控制流核心 | positive | **covered** | TC-TOOL-SEM-0104, TC-TOOL-SEM-0105 | test plan §3.6/§8.1 |
| `chapter:§8:negative` | §8 控制流核心 | negative | **covered** | TC-SEM-CFG-0001, TC-SEM-CFG-0005, TC-SEM-CFG-0006, TC-SEM-CFG-0008, TC-SEM-CFG-0009, TC-SEM-CFG-0022, TC-SEM-CFG-0023, TC-SEM-CFG-0024, TC-SEM-CFG-0025, TC-SEM-CFG-0026, TC-SEM-CFG-0027, TC-SEM-CFG-0028, TC-SEM-CFG-0029 | test plan §3.6/§8.1 |
| `chapter:§9:positive` | §9 函数 | positive | **covered** | TC-TOOL-SEM-0106, TC-TOOL-SEM-0109 | test plan §3.6/§8.1 |
| `chapter:§9:negative` | §9 函数 | negative | **covered** | TC-SEM-CFG-0012, TC-SEM-CFG-0013, TC-SEM-CALL-0101, TC-SEM-CALL-0105, TC-SEM-CALL-0108, TC-SEM-CALL-0113, TC-SEM-CALL-0120, TC-SEM-CALL-0125, TC-SEM-ANN-0201, TC-SEM-ANN-0234, TC-SEM-ANN-0235, TC-SEM-ANN-0236, TC-SEM-ANN-0237, TC-SEM-ANN-0238, TC-SEM-ANN-0239, TC-SEM-ANN-0240, TC-SEM-ANN-0241 | test plan §3.6/§8.1 |
| `chapter:§10:positive` | §10 安全模型 | positive | **covered** | TC-TOOL-SEM-0107, TC-TOOL-SEM-0119 | test plan §3.6/§8.1 |
| `chapter:§10:negative` | §10 安全模型 | negative | **covered** | TC-SEM-SAFE-0101, TC-SEM-SAFE-0109, TC-SEM-SAFE-0110, TC-SEM-SAFE-0115, TC-SEM-SAFE-0116, TC-SEM-CALL-0108, TC-SEM-CALL-0109, TC-SEM-CALL-0114, TC-SEM-CALL-0121 | test plan §3.6/§8.1 |
| `chapter:§11:positive` | §11 优化契约 | positive | **covered** | TC-TOOL-SEM-0109, TC-TOOL-SEM-0110 | test plan §3.6/§8.1 |
| `chapter:§11:negative` | §11 优化契约 | negative | **covered** | TC-SEM-ANN-0206, TC-SEM-ANN-0224 | test plan §3.6/§8.1 |
| `chapter:§12:positive` | §12 标准 I/O 与运行时 | positive | **covered** | TC-RT-IO-0001, TC-RT-IO-0002, TC-RT-IO-0006 | test plan §3.6/§8.1 |
| `chapter:§12:negative` | §12 标准 I/O 与运行时 | negative | **covered** | TC-RT-IO-0003, TC-RT-IO-0004, TC-RT-IO-0005 | test plan §3.6/§8.1 |
| `chapter:§13:positive` | §13 诊断/首诊/位置/95 码 | positive | **covered** | TC-RT-CTRL-0002, TC-RT-MEM-0005, TC-RT-INT-0001 | test plan §3.6/§8.1 |
| `chapter:§13:negative` | §13 诊断/首诊/位置/95 码 | negative | **covered** | TC-SEM-CFG-0016, TC-SEM-CFG-0017, TC-CT-ORDER-0001, TC-CT-ORDER-0002, TC-CT-STAGE-0001 | test plan §3.6/§8.1 |
| `chapter:§14:positive` | §14 平台档案与实现验证 | positive | **covered** | TC-TOOL-SEM-0009, TC-TOOL-SEM-0010 | test plan §3.6/§8.1 |
| `chapter:§14:negative` | §14 平台档案与实现验证 | negative | **covered** | TC-SEM-LAYOUT-0001, TC-SEM-CONV-0003 | test plan §3.6/§8.1 |
| `chapter:§15:positive` | §15 形式化语法（EBNF） | positive | **covered** | TC-TOOL-SYN-0001, TC-TOOL-SYN-0009 | test plan §3.6/§8.1 |
| `chapter:§15:negative` | §15 形式化语法（EBNF） | negative | **covered** | TC-SYN-GRAM-0001, TC-SYN-GRAM-0004 | test plan §3.6/§8.1 |

### Diagnostic code (`code`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `code:TC_CE_SYNTAX:trigger` | TC_CE_SYNTAX | trigger | **covered** | TC-LEX-SYN-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SYNTAX:no_false_positive` | TC_CE_SYNTAX | no_false_positive | **covered** | TC-TOOL-SYN-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SYNTAX:position` | TC_CE_SYNTAX | position | **covered** | TC-LEX-SYN-0001, TC-SYN-END-0006, TC-SYN-OP-0010, TC-LEX-SYN-0031, TC-LEX-SYN-0032 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SYNTAX:stage` | TC_CE_SYNTAX | stage | **covered** | TC-LEX-SYN-0001, TC-SYN-OP-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_DIRECTIVE:trigger` | TC_CE_COND_DIRECTIVE | trigger | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_DIRECTIVE:no_false_positive` | TC_CE_COND_DIRECTIVE | no_false_positive | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_DIRECTIVE:position` | TC_CE_COND_DIRECTIVE | position | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_DIRECTIVE:stage` | TC_CE_COND_DIRECTIVE | stage | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_DEPTH:trigger` | TC_CE_COND_DEPTH | trigger | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_DEPTH:no_false_positive` | TC_CE_COND_DEPTH | no_false_positive | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_DEPTH:position` | TC_CE_COND_DEPTH | position | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_DEPTH:stage` | TC_CE_COND_DEPTH | stage | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_EXPRESSION:trigger` | TC_CE_COND_EXPRESSION | trigger | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_EXPRESSION:no_false_positive` | TC_CE_COND_EXPRESSION | no_false_positive | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_EXPRESSION:position` | TC_CE_COND_EXPRESSION | position | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_EXPRESSION:stage` | TC_CE_COND_EXPRESSION | stage | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_UNKNOWN_NAME:trigger` | TC_CE_COND_UNKNOWN_NAME | trigger | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_UNKNOWN_NAME:no_false_positive` | TC_CE_COND_UNKNOWN_NAME | no_false_positive | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_UNKNOWN_NAME:position` | TC_CE_COND_UNKNOWN_NAME | position | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_COND_UNKNOWN_NAME:stage` | TC_CE_COND_UNKNOWN_NAME | stage | **uncovered** | — | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_END:trigger` | TC_CE_MISSING_END | trigger | **covered** | TC-SYN-END-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_END:no_false_positive` | TC_CE_MISSING_END | no_false_positive | **covered** | TC-TOOL-SYN-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_END:position` | TC_CE_MISSING_END | position | **covered** | TC-SYN-END-0004, TC-SYN-END-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_END:stage` | TC_CE_MISSING_END | stage | **covered** | TC-SYN-END-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MODULE_LAYER:trigger` | TC_CE_MODULE_LAYER | trigger | **covered** | TC-SYN-LAYER-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MODULE_LAYER:no_false_positive` | TC_CE_MODULE_LAYER | no_false_positive | **covered** | TC-TOOL-SYN-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MODULE_LAYER:position` | TC_CE_MODULE_LAYER | position | **covered** | TC-SYN-LAYER-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MODULE_LAYER:stage` | TC_CE_MODULE_LAYER | stage | **covered** | TC-SYN-LAYER-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_VISIBILITY:trigger` | TC_CE_MISSING_VISIBILITY | trigger | **covered** | TC-SYN-VIS-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_VISIBILITY:no_false_positive` | TC_CE_MISSING_VISIBILITY | no_false_positive | **covered** | TC-TOOL-SYN-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_VISIBILITY:position` | TC_CE_MISSING_VISIBILITY | position | **covered** | TC-SYN-VIS-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_VISIBILITY:stage` | TC_CE_MISSING_VISIBILITY | stage | **covered** | TC-SYN-VIS-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PROGRAM_MODE_MISUSE:trigger` | TC_CE_PROGRAM_MODE_MISUSE | trigger | **covered** | TC-SYN-MODE-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PROGRAM_MODE_MISUSE:no_false_positive` | TC_CE_PROGRAM_MODE_MISUSE | no_false_positive | **covered** | TC-TOOL-SYN-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PROGRAM_MODE_MISUSE:position` | TC_CE_PROGRAM_MODE_MISUSE | position | **covered** | TC-SYN-MODE-0005, TC-SYN-SELF-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PROGRAM_MODE_MISUSE:stage` | TC_CE_PROGRAM_MODE_MISUSE | stage | **covered** | TC-SYN-MODE-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_VAR_MISSING_INIT:trigger` | TC_CE_VAR_MISSING_INIT | trigger | **covered** | TC-SYN-VAR-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_VAR_MISSING_INIT:no_false_positive` | TC_CE_VAR_MISSING_INIT | no_false_positive | **covered** | TC-TOOL-SYN-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_VAR_MISSING_INIT:position` | TC_CE_VAR_MISSING_INIT | position | **covered** | TC-SYN-VAR-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_VAR_MISSING_INIT:stage` | TC_CE_VAR_MISSING_INIT | stage | **covered** | TC-SYN-VAR-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_LEX_RANGE:trigger` | TC_CE_LITERAL_LEX_RANGE | trigger | **covered** | TC-LEX-SYN-0015 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_LEX_RANGE:no_false_positive` | TC_CE_LITERAL_LEX_RANGE | no_false_positive | **covered** | TC-TOOL-SYN-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_LEX_RANGE:position` | TC_CE_LITERAL_LEX_RANGE | position | **covered** | TC-LEX-SYN-0016 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_LEX_RANGE:stage` | TC_CE_LITERAL_LEX_RANGE | stage | **covered** | TC-LEX-SYN-0017 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNDEFINED_NAME:trigger` | TC_CE_UNDEFINED_NAME | trigger | **covered** | TC-SEM-NAME-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNDEFINED_NAME:no_false_positive` | TC_CE_UNDEFINED_NAME | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNDEFINED_NAME:position` | TC_CE_UNDEFINED_NAME | position | **covered** | TC-SEM-NAME-0007, TC-SEM-NAME-0112 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNDEFINED_NAME:stage` | TC_CE_UNDEFINED_NAME | stage | **covered** | TC-SEM-NAME-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_NAME:trigger` | TC_CE_DUPLICATE_NAME | trigger | **covered** | TC-SEM-NAME-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_NAME:no_false_positive` | TC_CE_DUPLICATE_NAME | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_NAME:position` | TC_CE_DUPLICATE_NAME | position | **covered** | TC-SEM-NAME-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_NAME:stage` | TC_CE_DUPLICATE_NAME | stage | **covered** | TC-SEM-NAME-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_MEMBER:trigger` | TC_CE_DUPLICATE_MEMBER | trigger | **covered** | TC-SEM-NAME-0102 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_MEMBER:no_false_positive` | TC_CE_DUPLICATE_MEMBER | no_false_positive | **covered** | TC-TOOL-SEM-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_MEMBER:position` | TC_CE_DUPLICATE_MEMBER | position | **covered** | TC-SEM-NAME-0102 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_MEMBER:stage` | TC_CE_DUPLICATE_MEMBER | stage | **covered** | TC-SEM-NAME-0102 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_PARAMETER:trigger` | TC_CE_DUPLICATE_PARAMETER | trigger | **covered** | TC-SEM-NAME-0103 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_PARAMETER:no_false_positive` | TC_CE_DUPLICATE_PARAMETER | no_false_positive | **covered** | TC-TOOL-SEM-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_PARAMETER:position` | TC_CE_DUPLICATE_PARAMETER | position | **covered** | TC-SEM-NAME-0103 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_PARAMETER:stage` | TC_CE_DUPLICATE_PARAMETER | stage | **covered** | TC-SEM-NAME-0103 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FUNCTION_SCOPE_ACCESS:trigger` | TC_CE_FUNCTION_SCOPE_ACCESS | trigger | **covered** | TC-SEM-NAME-0101, TC-SEM-NAME-0110 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FUNCTION_SCOPE_ACCESS:no_false_positive` | TC_CE_FUNCTION_SCOPE_ACCESS | no_false_positive | **covered** | TC-TOOL-SEM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FUNCTION_SCOPE_ACCESS:position` | TC_CE_FUNCTION_SCOPE_ACCESS | position | **covered** | TC-SEM-NAME-0101, TC-SEM-NAME-0110 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FUNCTION_SCOPE_ACCESS:stage` | TC_CE_FUNCTION_SCOPE_ACCESS | stage | **covered** | TC-SEM-NAME-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNDEFINED_FUNCTION:trigger` | TC_CE_UNDEFINED_FUNCTION | trigger | **covered** | TC-SEM-FUNC-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNDEFINED_FUNCTION:no_false_positive` | TC_CE_UNDEFINED_FUNCTION | no_false_positive | **covered** | TC-TOOL-SEM-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNDEFINED_FUNCTION:position` | TC_CE_UNDEFINED_FUNCTION | position | **covered** | TC-SEM-FUNC-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNDEFINED_FUNCTION:stage` | TC_CE_UNDEFINED_FUNCTION | stage | **covered** | TC-SEM-FUNC-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PRIVATE_ACCESS:trigger` | TC_CE_PRIVATE_ACCESS | trigger | **covered** | TC-SEM-NAME-0104, TC-SEM-NAME-0109, TC-SEM-NAME-0113, TC-SEM-ANN-0233 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PRIVATE_ACCESS:no_false_positive` | TC_CE_PRIVATE_ACCESS | no_false_positive | **covered** | TC-TOOL-SEM-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PRIVATE_ACCESS:position` | TC_CE_PRIVATE_ACCESS | position | **covered** | TC-SEM-NAME-0104, TC-SEM-FUNC-0102, TC-SEM-NAME-0113, TC-SEM-ANN-0233 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PRIVATE_ACCESS:stage` | TC_CE_PRIVATE_ACCESS | stage | **covered** | TC-SEM-NAME-0105 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PRIVATE_TYPE:trigger` | TC_CE_PRIVATE_TYPE | trigger | **covered** | TC-SEM-NAME-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PRIVATE_TYPE:no_false_positive` | TC_CE_PRIVATE_TYPE | no_false_positive | **covered** | TC-TOOL-SEM-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PRIVATE_TYPE:position` | TC_CE_PRIVATE_TYPE | position | **covered** | TC-SEM-NAME-0107 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PRIVATE_TYPE:stage` | TC_CE_PRIVATE_TYPE | stage | **covered** | TC-SEM-NAME-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NOT_FOUND:trigger` | TC_CE_IMPORT_NOT_FOUND | trigger | **covered** | TC-IMP-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NOT_FOUND:no_false_positive` | TC_CE_IMPORT_NOT_FOUND | no_false_positive | **covered** | TC-TOOL-SEM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NOT_FOUND:position` | TC_CE_IMPORT_NOT_FOUND | position | **covered** | TC-IMP-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NOT_FOUND:stage` | TC_CE_IMPORT_NOT_FOUND | stage | **covered** | TC-IMP-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NOT_LIB:trigger` | TC_CE_IMPORT_NOT_LIB | trigger | **covered** | TC-IMP-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NOT_LIB:no_false_positive` | TC_CE_IMPORT_NOT_LIB | no_false_positive | **covered** | TC-TOOL-SEM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NOT_LIB:position` | TC_CE_IMPORT_NOT_LIB | position | **covered** | TC-IMP-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NOT_LIB:stage` | TC_CE_IMPORT_NOT_LIB | stage | **covered** | TC-IMP-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_IMPORT:trigger` | TC_CE_DUPLICATE_IMPORT | trigger | **covered** | TC-IMP-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_IMPORT:no_false_positive` | TC_CE_DUPLICATE_IMPORT | no_false_positive | **covered** | TC-TOOL-SEM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_IMPORT:position` | TC_CE_DUPLICATE_IMPORT | position | **covered** | TC-IMP-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_IMPORT:stage` | TC_CE_DUPLICATE_IMPORT | stage | **covered** | TC-IMP-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CIRCULAR_IMPORT:trigger` | TC_CE_CIRCULAR_IMPORT | trigger | **covered** | TC-IMP-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CIRCULAR_IMPORT:no_false_positive` | TC_CE_CIRCULAR_IMPORT | no_false_positive | **covered** | TC-TOOL-SEM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CIRCULAR_IMPORT:position` | TC_CE_CIRCULAR_IMPORT | position | **covered** | TC-IMP-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CIRCULAR_IMPORT:stage` | TC_CE_CIRCULAR_IMPORT | stage | **covered** | TC-IMP-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NAME_CONFLICT:trigger` | TC_CE_IMPORT_NAME_CONFLICT | trigger | **covered** | TC-IMP-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NAME_CONFLICT:no_false_positive` | TC_CE_IMPORT_NAME_CONFLICT | no_false_positive | **covered** | TC-TOOL-SEM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NAME_CONFLICT:position` | TC_CE_IMPORT_NAME_CONFLICT | position | **covered** | TC-IMP-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMPORT_NAME_CONFLICT:stage` | TC_CE_IMPORT_NAME_CONFLICT | stage | **covered** | TC-IMP-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_LABEL:trigger` | TC_CE_DUPLICATE_LABEL | trigger | **covered** | TC-SEM-CFG-0005, TC-SEM-CFG-0025 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_LABEL:no_false_positive` | TC_CE_DUPLICATE_LABEL | no_false_positive | **covered** | TC-TOOL-SEM-0105 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_LABEL:position` | TC_CE_DUPLICATE_LABEL | position | **covered** | TC-SEM-CFG-0005, TC-SEM-CFG-0025 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_LABEL:stage` | TC_CE_DUPLICATE_LABEL | stage | **covered** | TC-SEM-CFG-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LABEL_NOT_FOUND:trigger` | TC_CE_LABEL_NOT_FOUND | trigger | **covered** | TC-SEM-CFG-0006, TC-SEM-CFG-0007, TC-SEM-CFG-0020, TC-SEM-CFG-0028 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LABEL_NOT_FOUND:no_false_positive` | TC_CE_LABEL_NOT_FOUND | no_false_positive | **covered** | TC-TOOL-SEM-0105, TC-TOOL-SEM-0118 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LABEL_NOT_FOUND:position` | TC_CE_LABEL_NOT_FOUND | position | **covered** | TC-SEM-CFG-0006, TC-SEM-CFG-0028 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LABEL_NOT_FOUND:stage` | TC_CE_LABEL_NOT_FOUND | stage | **covered** | TC-SEM-CFG-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_TYPE_MISMATCH:trigger` | TC_CE_TYPE_MISMATCH | trigger | **covered** | TC-SEM-TYPE-0001, TC-SEM-CALL-0117, TC-SEM-CALL-0120, TC-SEM-CALL-0122, TC-SEM-CFG-0015 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_TYPE_MISMATCH:no_false_positive` | TC_CE_TYPE_MISMATCH | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_TYPE_MISMATCH:position` | TC_CE_TYPE_MISMATCH | position | **covered** | TC-SEM-TYPE-0002, TC-SEM-FIELD-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_TYPE_MISMATCH:stage` | TC_CE_TYPE_MISMATCH | stage | **covered** | TC-SEM-TYPE-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_TYPE:trigger` | TC_CE_LITERAL_TYPE | trigger | **covered** | TC-SEM-LIT-0001, TC-SEM-CALL-0127 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_TYPE:no_false_positive` | TC_CE_LITERAL_TYPE | no_false_positive | **covered** | TC-TOOL-SEM-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_TYPE:position` | TC_CE_LITERAL_TYPE | position | **covered** | TC-SEM-LIT-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_TYPE:stage` | TC_CE_LITERAL_TYPE | stage | **covered** | TC-SEM-LIT-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_RANGE:trigger` | TC_CE_LITERAL_RANGE | trigger | **covered** | TC-SEM-LIT-0007, TC-SEM-CFG-0021 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_RANGE:no_false_positive` | TC_CE_LITERAL_RANGE | no_false_positive | **covered** | TC-TOOL-SEM-0003, TC-TOOL-SEM-0122 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_RANGE:position` | TC_CE_LITERAL_RANGE | position | **covered** | TC-SEM-LIT-0008, TC-SEM-CFG-0021 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_RANGE:stage` | TC_CE_LITERAL_RANGE | stage | **covered** | TC-SEM-LIT-0007, TC-SEM-CFG-0021 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LITERAL_RANGE:w32` | TC_CE_LITERAL_RANGE | w32 | **covered** | TC-SEM-LIT-0100, TC-SEM-LIT-0101 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_LITERAL_RANGE:w64` | TC_CE_LITERAL_RANGE | w64 | **covered** | TC-TOOL-SEM-0016 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_MODE:trigger` | TC_CE_MODE | trigger | **covered** | TC-SEM-MODE-0001, TC-SEM-MODE-0104, TC-SEM-MODE-0105 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MODE:no_false_positive` | TC_CE_MODE | no_false_positive | **covered** | TC-TOOL-SEM-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MODE:position` | TC_CE_MODE | position | **covered** | TC-SEM-MODE-0002, TC-SEM-MODE-0104, TC-SEM-MODE-0105 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MODE:stage` | TC_CE_MODE | stage | **covered** | TC-SEM-MODE-0001, TC-SEM-MODE-0104 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ANNOTATION:trigger` | TC_CE_ANNOTATION | trigger | **covered** | TC-SEM-MODE-0003, TC-SEM-ANN-0001, TC-SEM-ANN-0201, TC-SEM-ANN-0202, TC-SEM-ANN-0204, TC-SEM-ANN-0205, TC-SEM-ANN-0208, TC-SEM-ANN-0211, TC-SEM-ANN-0214, TC-SEM-ANN-0222, TC-SEM-ANN-0223, TC-SEM-ANN-0229, TC-SEM-ANN-0234, TC-SEM-ANN-0235, TC-SEM-ANN-0236, TC-SEM-ANN-0237, TC-SEM-ANN-0238, TC-SEM-ANN-0239, TC-SEM-ANN-0240, TC-SEM-ANN-0241, TC-SEM-ANN-0242, TC-SEM-ANN-0243, TC-SEM-ANN-0244, TC-SEM-ANN-0245, TC-SEM-ANN-0246, TC-SEM-ANN-0247, TC-SEM-ANN-0248, TC-SEM-ANN-0249, TC-SEM-ANN-0250, TC-SEM-ANN-0251, TC-SEM-ANN-0252, TC-SEM-ANN-0253, TC-SEM-ANN-0254, TC-SEM-ANN-0255, TC-SEM-ANN-0256, TC-SEM-ANN-0257, TC-SEM-ANN-0258 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ANNOTATION:no_false_positive` | TC_CE_ANNOTATION | no_false_positive | **covered** | TC-TOOL-SEM-0004, TC-TOOL-SEM-0017, TC-TOOL-SEM-0109, TC-TOOL-SEM-0111, TC-TOOL-SEM-0124, TC-TOOL-SEM-0126, TC-TOOL-SEM-0129, TC-TOOL-SEM-0130, TC-TOOL-SEM-0131, TC-TOOL-SEM-0132, TC-TOOL-SEM-0133, TC-TOOL-SEM-0134, TC-TOOL-SEM-0135, TC-TOOL-SEM-0137, TC-TOOL-SEM-0138, TC-TOOL-SEM-0139, TC-TOOL-SEM-0141 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ANNOTATION:position` | TC_CE_ANNOTATION | position | **covered** | TC-SEM-MODE-0003, TC-SEM-ANN-0001, TC-SEM-ANN-0201, TC-SEM-ANN-0203, TC-SEM-ANN-0211, TC-SEM-ANN-0214, TC-SEM-ANN-0222, TC-SEM-ANN-0234, TC-SEM-ANN-0235, TC-SEM-ANN-0236, TC-SEM-ANN-0237, TC-SEM-ANN-0238, TC-SEM-ANN-0239, TC-SEM-ANN-0240, TC-SEM-ANN-0241, TC-SEM-ANN-0242, TC-SEM-ANN-0243, TC-SEM-ANN-0244, TC-SEM-ANN-0245, TC-SEM-ANN-0246, TC-SEM-ANN-0247, TC-SEM-ANN-0248, TC-SEM-ANN-0249, TC-SEM-ANN-0250, TC-SEM-ANN-0251 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ANNOTATION:stage` | TC_CE_ANNOTATION | stage | **covered** | TC-SEM-MODE-0003, TC-SEM-ANN-0201 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ANNOTATION:w32` | TC_CE_ANNOTATION | w32 | **covered** | TC-SEM-ANN-0001 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_ANNOTATION:w64` | TC_CE_ANNOTATION | w64 | **covered** | TC-TOOL-SEM-0017 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_OPERAND_COUNT:trigger` | TC_CE_OPERAND_COUNT | trigger | **covered** | TC-SEM-OP-0001, TC-SEM-OP-0004, TC-SEM-OP-0005, TC-SEM-OP-0006, TC-SEM-OP-0007, TC-SEM-OP-0008, TC-SEM-OP-0009, TC-SEM-OP-0010, TC-SEM-OP-0011, TC-SEM-OP-0012, TC-SEM-OP-0013, TC-SEM-OP-0014, TC-SEM-OP-0015, TC-SEM-OP-0016, TC-SEM-OP-0017, TC-SEM-OP-0018, TC-SEM-OP-0019, TC-SEM-OP-0020, TC-SEM-OP-0021, TC-SEM-OP-0022, TC-SEM-OP-0023, TC-SEM-OP-0024, TC-SEM-OP-0028, TC-SEM-OP-0101, TC-SEM-OP-0108, TC-SEM-OP-0109, TC-SEM-OP-0111, TC-SEM-NAME-0111, TC-SEM-CFG-0010, TC-SEM-CFG-0018, TC-SEM-CFG-0026 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_OPERAND_COUNT:no_false_positive` | TC_CE_OPERAND_COUNT | no_false_positive | **covered** | TC-TOOL-SEM-0001, TC-TOOL-SEM-0112 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_OPERAND_COUNT:position` | TC_CE_OPERAND_COUNT | position | **covered** | TC-SEM-OP-0002, TC-SEM-OP-0004, TC-SEM-OP-0013, TC-SEM-OP-0018, TC-SEM-OP-0019, TC-SEM-FIELD-0009, TC-SEM-CFG-0010, TC-SEM-CFG-0018, TC-SEM-CFG-0026 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_OPERAND_COUNT:stage` | TC_CE_OPERAND_COUNT | stage | **covered** | TC-SEM-OP-0001, TC-SEM-OP-0004, TC-SEM-OP-0013, TC-SEM-CFG-0010 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONDITION_TYPE:trigger` | TC_CE_CONDITION_TYPE | trigger | **covered** | TC-SEM-CFG-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONDITION_TYPE:no_false_positive` | TC_CE_CONDITION_TYPE | no_false_positive | **covered** | TC-TOOL-SEM-0112, TC-TOOL-SEM-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONDITION_TYPE:position` | TC_CE_CONDITION_TYPE | position | **covered** | TC-SEM-CFG-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONDITION_TYPE:stage` | TC_CE_CONDITION_TYPE | stage | **covered** | TC-SEM-CFG-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_TYPE:trigger` | TC_CE_RETURN_TYPE | trigger | **covered** | TC-SEM-CFG-0012 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_TYPE:no_false_positive` | TC_CE_RETURN_TYPE | no_false_positive | **covered** | TC-TOOL-SEM-0106, TC-TOOL-SEM-0104 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_TYPE:position` | TC_CE_RETURN_TYPE | position | **covered** | TC-SEM-CFG-0012 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_TYPE:stage` | TC_CE_RETURN_TYPE | stage | **covered** | TC-SEM-CFG-0012 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_FORM:trigger` | TC_CE_RETURN_FORM | trigger | **covered** | TC-SEM-CFG-0013, TC-SEM-CFG-0014 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_FORM:no_false_positive` | TC_CE_RETURN_FORM | no_false_positive | **covered** | TC-TOOL-SEM-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_FORM:position` | TC_CE_RETURN_FORM | position | **covered** | TC-SEM-CFG-0013, TC-SEM-CFG-0014 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_FORM:stage` | TC_CE_RETURN_FORM | stage | **covered** | TC-SEM-CFG-0013 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_OUTSIDE_FUNCTION:trigger` | TC_CE_RETURN_OUTSIDE_FUNCTION | trigger | **covered** | TC-SEM-CFG-0011 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_OUTSIDE_FUNCTION:no_false_positive` | TC_CE_RETURN_OUTSIDE_FUNCTION | no_false_positive | **covered** | TC-TOOL-SEM-0106, TC-TOOL-SEM-0104 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_OUTSIDE_FUNCTION:position` | TC_CE_RETURN_OUTSIDE_FUNCTION | position | **covered** | TC-SEM-CFG-0011 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_RETURN_OUTSIDE_FUNCTION:stage` | TC_CE_RETURN_OUTSIDE_FUNCTION | stage | **covered** | TC-SEM-CFG-0011 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_RETURN:trigger` | TC_CE_MISSING_RETURN | trigger | **covered** | TC-SEM-CFG-0001, TC-SEM-CFG-0002, TC-SEM-CFG-0003, TC-SEM-CFG-0004, TC-SEM-CFG-0019, TC-SEM-CFG-0022, TC-SEM-CFG-0023, TC-SEM-CFG-0027 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_RETURN:no_false_positive` | TC_CE_MISSING_RETURN | no_false_positive | **covered** | TC-TOOL-SEM-0104 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_RETURN:position` | TC_CE_MISSING_RETURN | position | **covered** | TC-SEM-CFG-0001, TC-SEM-CFG-0002, TC-SEM-CFG-0022, TC-SEM-CFG-0023, TC-SEM-CFG-0027 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_RETURN:stage` | TC_CE_MISSING_RETURN | stage | **covered** | TC-SEM-CFG-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ARGUMENT_COUNT:trigger` | TC_CE_ARGUMENT_COUNT | trigger | **covered** | TC-SEM-CALL-0104 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ARGUMENT_COUNT:no_false_positive` | TC_CE_ARGUMENT_COUNT | no_false_positive | **covered** | TC-TOOL-SEM-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ARGUMENT_COUNT:position` | TC_CE_ARGUMENT_COUNT | position | **covered** | TC-SEM-CALL-0104 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ARGUMENT_COUNT:stage` | TC_CE_ARGUMENT_COUNT | stage | **covered** | TC-SEM-CALL-0104 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ARGUMENT_ORDER:trigger` | TC_CE_ARGUMENT_ORDER | trigger | **covered** | TC-SEM-CALL-0105, TC-SEM-CALL-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ARGUMENT_ORDER:no_false_positive` | TC_CE_ARGUMENT_ORDER | no_false_positive | **covered** | TC-TOOL-SEM-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ARGUMENT_ORDER:position` | TC_CE_ARGUMENT_ORDER | position | **covered** | TC-SEM-CALL-0105, TC-SEM-CALL-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ARGUMENT_ORDER:stage` | TC_CE_ARGUMENT_ORDER | stage | **covered** | TC-SEM-CALL-0105 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNKNOWN_ARGUMENT:trigger` | TC_CE_UNKNOWN_ARGUMENT | trigger | **covered** | TC-SEM-CALL-0102, TC-SEM-CALL-0115 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNKNOWN_ARGUMENT:no_false_positive` | TC_CE_UNKNOWN_ARGUMENT | no_false_positive | **covered** | TC-TOOL-SEM-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNKNOWN_ARGUMENT:position` | TC_CE_UNKNOWN_ARGUMENT | position | **covered** | TC-SEM-CALL-0102 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNKNOWN_ARGUMENT:stage` | TC_CE_UNKNOWN_ARGUMENT | stage | **covered** | TC-SEM-CALL-0102 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_ARGUMENT:trigger` | TC_CE_DUPLICATE_ARGUMENT | trigger | **covered** | TC-SEM-CALL-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_ARGUMENT:no_false_positive` | TC_CE_DUPLICATE_ARGUMENT | no_false_positive | **covered** | TC-TOOL-SEM-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_ARGUMENT:position` | TC_CE_DUPLICATE_ARGUMENT | position | **covered** | TC-SEM-CALL-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_ARGUMENT:stage` | TC_CE_DUPLICATE_ARGUMENT | stage | **covered** | TC-SEM-CALL-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_ARGUMENT:trigger` | TC_CE_MISSING_ARGUMENT | trigger | **covered** | TC-SEM-CALL-0103 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_ARGUMENT:no_false_positive` | TC_CE_MISSING_ARGUMENT | no_false_positive | **covered** | TC-TOOL-SEM-0106 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_ARGUMENT:position` | TC_CE_MISSING_ARGUMENT | position | **covered** | TC-SEM-CALL-0103 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_ARGUMENT:stage` | TC_CE_MISSING_ARGUMENT | stage | **covered** | TC-SEM-CALL-0103 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNKNOWN_FIELD:trigger` | TC_CE_UNKNOWN_FIELD | trigger | **covered** | TC-SEM-FIELD-0001, TC-SEM-OP-0026 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNKNOWN_FIELD:no_false_positive` | TC_CE_UNKNOWN_FIELD | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNKNOWN_FIELD:position` | TC_CE_UNKNOWN_FIELD | position | **covered** | TC-SEM-FIELD-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNKNOWN_FIELD:stage` | TC_CE_UNKNOWN_FIELD | stage | **covered** | TC-SEM-FIELD-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_FIELD:trigger` | TC_CE_MISSING_FIELD | trigger | **covered** | TC-SEM-FIELD-0004, TC-SEM-OP-0025 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_FIELD:no_false_positive` | TC_CE_MISSING_FIELD | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_FIELD:position` | TC_CE_MISSING_FIELD | position | **covered** | TC-SEM-FIELD-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_MISSING_FIELD:stage` | TC_CE_MISSING_FIELD | stage | **covered** | TC-SEM-FIELD-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_FIELD:trigger` | TC_CE_DUPLICATE_FIELD | trigger | **covered** | TC-SEM-FIELD-0005, TC-SEM-OP-0027 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_FIELD:no_false_positive` | TC_CE_DUPLICATE_FIELD | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_FIELD:position` | TC_CE_DUPLICATE_FIELD | position | **covered** | TC-SEM-FIELD-0010 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_FIELD:stage` | TC_CE_DUPLICATE_FIELD | stage | **covered** | TC-SEM-FIELD-0010 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_STRUCT_SELF_VALUE:trigger` | TC_CE_STRUCT_SELF_VALUE | trigger | **covered** | TC-SEM-NAME-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_STRUCT_SELF_VALUE:no_false_positive` | TC_CE_STRUCT_SELF_VALUE | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_STRUCT_SELF_VALUE:position` | TC_CE_STRUCT_SELF_VALUE | position | **covered** | TC-SEM-NAME-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_STRUCT_SELF_VALUE:stage` | TC_CE_STRUCT_SELF_VALUE | stage | **covered** | TC-SEM-NAME-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_EMPTY_STRUCT:trigger` | TC_CE_EMPTY_STRUCT | trigger | **covered** | TC-SEM-NAME-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_EMPTY_STRUCT:no_false_positive` | TC_CE_EMPTY_STRUCT | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_EMPTY_STRUCT:position` | TC_CE_EMPTY_STRUCT | position | **covered** | TC-SEM-NAME-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_EMPTY_STRUCT:stage` | TC_CE_EMPTY_STRUCT | stage | **covered** | TC-SEM-NAME-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_EMPTY_ENUM:trigger` | TC_CE_EMPTY_ENUM | trigger | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_EMPTY_ENUM:no_false_positive` | TC_CE_EMPTY_ENUM | no_false_positive | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_EMPTY_ENUM:position` | TC_CE_EMPTY_ENUM | position | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_EMPTY_ENUM:stage` | TC_CE_EMPTY_ENUM | stage | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_ENUMERATOR:trigger` | TC_CE_DUPLICATE_ENUMERATOR | trigger | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_ENUMERATOR:no_false_positive` | TC_CE_DUPLICATE_ENUMERATOR | no_false_positive | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_ENUMERATOR:position` | TC_CE_DUPLICATE_ENUMERATOR | position | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_DUPLICATE_ENUMERATOR:stage` | TC_CE_DUPLICATE_ENUMERATOR | stage | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ENUM_UNDERLYING_TYPE:trigger` | TC_CE_ENUM_UNDERLYING_TYPE | trigger | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ENUM_UNDERLYING_TYPE:no_false_positive` | TC_CE_ENUM_UNDERLYING_TYPE | no_false_positive | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ENUM_UNDERLYING_TYPE:position` | TC_CE_ENUM_UNDERLYING_TYPE | position | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ENUM_UNDERLYING_TYPE:stage` | TC_CE_ENUM_UNDERLYING_TYPE | stage | **covered** | TC-UNIT-ENUM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ENUM_VALUE_RANGE:trigger` | TC_CE_ENUM_VALUE_RANGE | trigger | **covered** | TC-UNIT-ENUM-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ENUM_VALUE_RANGE:no_false_positive` | TC_CE_ENUM_VALUE_RANGE | no_false_positive | **covered** | TC-UNIT-ENUM-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ENUM_VALUE_RANGE:position` | TC_CE_ENUM_VALUE_RANGE | position | **covered** | TC-UNIT-ENUM-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ENUM_VALUE_RANGE:stage` | TC_CE_ENUM_VALUE_RANGE | stage | **covered** | TC-UNIT-ENUM-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LAYOUT_OVERFLOW:trigger` | TC_CE_LAYOUT_OVERFLOW | trigger | **covered** | TC-SEM-LAYOUT-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LAYOUT_OVERFLOW:no_false_positive` | TC_CE_LAYOUT_OVERFLOW | no_false_positive | **covered** | TC-TOOL-SEM-0009 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LAYOUT_OVERFLOW:position` | TC_CE_LAYOUT_OVERFLOW | position | **covered** | TC-SEM-LAYOUT-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LAYOUT_OVERFLOW:stage` | TC_CE_LAYOUT_OVERFLOW | stage | **covered** | TC-SEM-LAYOUT-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_LAYOUT_OVERFLOW:w32` | TC_CE_LAYOUT_OVERFLOW | w32 | **covered** | TC-SEM-LAYOUT-0001 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_LAYOUT_OVERFLOW:w64` | TC_CE_LAYOUT_OVERFLOW | w64 | **covered** | TC-SEM-LAYOUT-0002 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_FIELD_ORDER:trigger` | TC_CE_FIELD_ORDER | trigger | **covered** | TC-SEM-FIELD-0007 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FIELD_ORDER:no_false_positive` | TC_CE_FIELD_ORDER | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FIELD_ORDER:position` | TC_CE_FIELD_ORDER | position | **covered** | TC-SEM-FIELD-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FIELD_ORDER:stage` | TC_CE_FIELD_ORDER | stage | **covered** | TC-SEM-FIELD-0007 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMMUTABLE_FIELD:trigger` | TC_CE_IMMUTABLE_FIELD | trigger | **covered** | TC-SEM-FIELD-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMMUTABLE_FIELD:no_false_positive` | TC_CE_IMMUTABLE_FIELD | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMMUTABLE_FIELD:position` | TC_CE_IMMUTABLE_FIELD | position | **covered** | TC-SEM-FIELD-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_IMMUTABLE_FIELD:stage` | TC_CE_IMMUTABLE_FIELD | stage | **covered** | TC-SEM-FIELD-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_ASSIGNMENT:trigger` | TC_CE_CONST_ASSIGNMENT | trigger | **covered** | TC-SEM-ASSIGN-0001, TC-SEM-CALL-0125 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_ASSIGNMENT:no_false_positive` | TC_CE_CONST_ASSIGNMENT | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_ASSIGNMENT:position` | TC_CE_CONST_ASSIGNMENT | position | **covered** | TC-SEM-ASSIGN-0102, TC-SEM-CALL-0125 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_ASSIGNMENT:stage` | TC_CE_CONST_ASSIGNMENT | stage | **covered** | TC-SEM-ASSIGN-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PARAMETER_ASSIGNMENT:trigger` | TC_CE_PARAMETER_ASSIGNMENT | trigger | **covered** | TC-SEM-ASSIGN-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PARAMETER_ASSIGNMENT:no_false_positive` | TC_CE_PARAMETER_ASSIGNMENT | no_false_positive | **covered** | TC-TOOL-SEM-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PARAMETER_ASSIGNMENT:position` | TC_CE_PARAMETER_ASSIGNMENT | position | **covered** | TC-SEM-ASSIGN-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_PARAMETER_ASSIGNMENT:stage` | TC_CE_PARAMETER_ASSIGNMENT | stage | **covered** | TC-SEM-ASSIGN-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNINITIALIZED:trigger` | TC_CE_UNINITIALIZED | trigger | **covered** | TC-SEM-DI-0001, TC-SEM-DI-0004, TC-SEM-DI-0005, TC-SEM-DI-0006, TC-SEM-DI-0009, TC-SEM-CFG-0024, TC-SEM-CFG-0029 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNINITIALIZED:no_false_positive` | TC_CE_UNINITIALIZED | no_false_positive | **covered** | TC-TOOL-SEM-0101, TC-TOOL-SEM-0102, TC-TOOL-SEM-0103, TC-TOOL-SEM-0115, TC-TOOL-SEM-0117, TC-TOOL-SEM-0123 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNINITIALIZED:position` | TC_CE_UNINITIALIZED | position | **covered** | TC-SEM-DI-0001, TC-SEM-DI-0007, TC-SEM-DI-0008, TC-SEM-CFG-0024, TC-SEM-CFG-0029 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNINITIALIZED:stage` | TC_CE_UNINITIALIZED | stage | **covered** | TC-SEM-DI-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ADDR_OF_CONST:trigger` | TC_CE_ADDR_OF_CONST | trigger | **covered** | TC-SEM-ASSIGN-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ADDR_OF_CONST:no_false_positive` | TC_CE_ADDR_OF_CONST | no_false_positive | **covered** | TC-TOOL-SEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ADDR_OF_CONST:position` | TC_CE_ADDR_OF_CONST | position | **covered** | TC-SEM-ASSIGN-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ADDR_OF_CONST:stage` | TC_CE_ADDR_OF_CONST | stage | **covered** | TC-SEM-ASSIGN-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_BITCAST_WIDTH:trigger` | TC_CE_BITCAST_WIDTH | trigger | **covered** | TC-SEM-CONV-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_BITCAST_WIDTH:no_false_positive` | TC_CE_BITCAST_WIDTH | no_false_positive | **covered** | TC-TOOL-SEM-0002, TC-TOOL-SEM-0015 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_BITCAST_WIDTH:position` | TC_CE_BITCAST_WIDTH | position | **covered** | TC-SEM-CONV-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_BITCAST_WIDTH:stage` | TC_CE_BITCAST_WIDTH | stage | **covered** | TC-SEM-CONV-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_BITCAST_WIDTH:w32` | TC_CE_BITCAST_WIDTH | w32 | **covered** | TC-SEM-CONV-0003, TC-SEM-CONV-0005 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_BITCAST_WIDTH:w64` | TC_CE_BITCAST_WIDTH | w64 | **covered** | TC-SEM-CONV-0001, TC-SEM-CONV-0004 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_TRUNC_WIDTH:trigger` | TC_CE_TRUNC_WIDTH | trigger | **covered** | TC-SEM-CONV-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_TRUNC_WIDTH:no_false_positive` | TC_CE_TRUNC_WIDTH | no_false_positive | **covered** | TC-TOOL-SEM-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_TRUNC_WIDTH:position` | TC_CE_TRUNC_WIDTH | position | **covered** | TC-SEM-CONV-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_TRUNC_WIDTH:stage` | TC_CE_TRUNC_WIDTH | stage | **covered** | TC-SEM-CONV-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_TRUNC_WIDTH:w32` | TC_CE_TRUNC_WIDTH | w32 | **covered** | TC-SEM-CONV-0007 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_TRUNC_WIDTH:w64` | TC_CE_TRUNC_WIDTH | w64 | **covered** | TC-SEM-CONV-0006 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_SWITCH_TYPE:trigger` | TC_CE_SWITCH_TYPE | trigger | **covered** | TC-SEM-CFG-0009 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SWITCH_TYPE:no_false_positive` | TC_CE_SWITCH_TYPE | no_false_positive | **covered** | TC-TOOL-SEM-0112 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SWITCH_TYPE:position` | TC_CE_SWITCH_TYPE | position | **covered** | TC-SEM-CFG-0009 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SWITCH_TYPE:stage` | TC_CE_SWITCH_TYPE | stage | **covered** | TC-SEM-CFG-0009 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_VOID:trigger` | TC_CE_VOID | trigger | **covered** | TC-SEM-VOID-0001, TC-SEM-CALL-0112, TC-SEM-CALL-0123 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_VOID:no_false_positive` | TC_CE_VOID | no_false_positive | **covered** | TC-TOOL-SEM-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_VOID:position` | TC_CE_VOID | position | **covered** | TC-SEM-VOID-0002, TC-SEM-VOID-0003, TC-SEM-CALL-0112, TC-SEM-CALL-0123 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_VOID:stage` | TC_CE_VOID | stage | **covered** | TC-SEM-VOID-0001, TC-SEM-CALL-0112, TC-SEM-CALL-0123 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNSAFE_OPERATION:trigger` | TC_CE_UNSAFE_OPERATION | trigger | **covered** | TC-SEM-SAFE-0101, TC-SEM-SAFE-0102, TC-SEM-SAFE-0103, TC-SEM-SAFE-0104, TC-SEM-SAFE-0105, TC-SEM-SAFE-0106, TC-SEM-SAFE-0107, TC-SEM-SAFE-0108, TC-SEM-SAFE-0112, TC-SEM-SAFE-0113, TC-SEM-SAFE-0115, TC-SEM-SAFE-0117, TC-SEM-CALL-0116 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNSAFE_OPERATION:no_false_positive` | TC_CE_UNSAFE_OPERATION | no_false_positive | **covered** | TC-TOOL-SEM-0107, TC-TOOL-SEM-0108, TC-TOOL-SEM-0113, TC-TOOL-SEM-0119 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNSAFE_OPERATION:position` | TC_CE_UNSAFE_OPERATION | position | **covered** | TC-SEM-SAFE-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNSAFE_OPERATION:stage` | TC_CE_UNSAFE_OPERATION | stage | **covered** | TC-SEM-SAFE-0101 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNSAFE_CALL:trigger` | TC_CE_UNSAFE_CALL | trigger | **covered** | TC-SEM-CALL-0108 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNSAFE_CALL:no_false_positive` | TC_CE_UNSAFE_CALL | no_false_positive | **covered** | TC-TOOL-SEM-0107 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNSAFE_CALL:position` | TC_CE_UNSAFE_CALL | position | **covered** | TC-SEM-CALL-0108 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_UNSAFE_CALL:stage` | TC_CE_UNSAFE_CALL | stage | **covered** | TC-SEM-CALL-0108 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FAST_CALL:trigger` | TC_CE_FAST_CALL | trigger | **covered** | TC-SEM-CALL-0109, TC-SEM-CALL-0110, TC-SEM-CALL-0107, TC-SEM-CALL-0114, TC-SEM-CALL-0124, TC-SEM-CALL-0126 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FAST_CALL:no_false_positive` | TC_CE_FAST_CALL | no_false_positive | **covered** | TC-TOOL-SEM-0107 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FAST_CALL:position` | TC_CE_FAST_CALL | position | **covered** | TC-SEM-CALL-0109 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_FAST_CALL:stage` | TC_CE_FAST_CALL | stage | **covered** | TC-SEM-CALL-0109 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SAFE_VIOLATION:trigger` | TC_CE_SAFE_VIOLATION | trigger | **covered** | TC-SEM-SAFE-0109, TC-SEM-SAFE-0110, TC-SEM-SAFE-0111, TC-SEM-CALL-0111, TC-SEM-SAFE-0114, TC-SEM-SAFE-0116, TC-SEM-CALL-0121 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SAFE_VIOLATION:no_false_positive` | TC_CE_SAFE_VIOLATION | no_false_positive | **covered** | TC-TOOL-SEM-0109, TC-TOOL-SEM-0114 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SAFE_VIOLATION:position` | TC_CE_SAFE_VIOLATION | position | **covered** | TC-SEM-SAFE-0109, TC-SEM-SAFE-0110 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_SAFE_VIOLATION:stage` | TC_CE_SAFE_VIOLATION | stage | **covered** | TC-SEM-SAFE-0109 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FORM:trigger` | TC_CE_CONST_FORM | trigger | **covered** | TC-SEM-CONST-0001, TC-SEM-CONST-0004, TC-SEM-CONST-0005, TC-SEM-CONST-0006, TC-SEM-CONST-0007, TC-SEM-CONST-0008, TC-SEM-CONST-0009, TC-SEM-CONST-0010, TC-SEM-CONST-0011, TC-SEM-CONST-0012, TC-SEM-CONST-0013, TC-SEM-CONST-0014, TC-SEM-CONST-0015, TC-SEM-CONST-0016, TC-SEM-CONST-0017, TC-SEM-CONST-0018, TC-SEM-CONST-0019, TC-SEM-CONST-0020, TC-SEM-CONST-0021, TC-SEM-CONST-0022, TC-SEM-CONST-0023, TC-SEM-CONST-0024, TC-SEM-CONST-0025, TC-SEM-CONST-0026 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FORM:no_false_positive` | TC_CE_CONST_FORM | no_false_positive | **covered** | TC-TOOL-SEM-0001, TC-TOOL-SEM-0142, TC-TOOL-SEM-0143, TC-TOOL-SEM-0144, TC-TOOL-SEM-0145 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FORM:position` | TC_CE_CONST_FORM | position | **covered** | TC-SEM-CONST-0002, TC-SEM-CONST-0003, TC-SEM-CONST-0004, TC-SEM-CONST-0006, TC-SEM-CONST-0007, TC-SEM-CONST-0008, TC-SEM-CONST-0009, TC-SEM-CONST-0010, TC-SEM-CONST-0011, TC-SEM-CONST-0012, TC-SEM-CONST-0013, TC-SEM-CONST-0014, TC-SEM-CONST-0015, TC-SEM-CONST-0016, TC-SEM-CONST-0017, TC-SEM-CONST-0018, TC-SEM-CONST-0019, TC-SEM-CONST-0020, TC-SEM-CONST-0021, TC-SEM-CONST-0022, TC-SEM-CONST-0023, TC-SEM-CONST-0024, TC-SEM-CONST-0025, TC-SEM-CONST-0026 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FORM:stage` | TC_CE_CONST_FORM | stage | **covered** | TC-SEM-CONST-0001, TC-SEM-CONST-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_OVERFLOW:trigger` | TC_CE_CONST_OVERFLOW | trigger | **covered** | TC-CT-OVERFLOW-0001, TC-CT-OVERFLOW-0002, TC-CT-OVERFLOW-0003, TC-CT-OVERFLOW-0004, TC-CT-ORDER-0005, TC-CT-STATIC-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_OVERFLOW:no_false_positive` | TC_CE_CONST_OVERFLOW | no_false_positive | **covered** | TC-TOOL-CT-NOFP-0001, TC-TOOL-CT-WCAST-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_OVERFLOW:position` | TC_CE_CONST_OVERFLOW | position | **covered** | TC-CT-OVERFLOW-0001, TC-CT-OVERFLOW-0004, TC-CT-STATIC-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_OVERFLOW:stage` | TC_CE_CONST_OVERFLOW | stage | **covered** | TC-CT-OVERFLOW-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_OVERFLOW:w32` | TC_CE_CONST_OVERFLOW | w32 | **covered** | TC-CT-OVERFLOW-0004 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_CONST_OVERFLOW:w64` | TC_CE_CONST_OVERFLOW | w64 | **covered** | TC-CT-ORDER-0005 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_CONST_DIV_ZERO:trigger` | TC_CE_CONST_DIV_ZERO | trigger | **covered** | TC-CT-DIVZERO-0001, TC-CT-DIVZERO-0002, TC-CT-DIVZERO-0003, TC-CT-ORDER-0003, TC-CT-ORDER-0004, TC-CT-ORDER-0006, TC-CT-ORDER-0007 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_DIV_ZERO:no_false_positive` | TC_CE_CONST_DIV_ZERO | no_false_positive | **covered** | TC-TOOL-CT-NOFP-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_DIV_ZERO:position` | TC_CE_CONST_DIV_ZERO | position | **covered** | TC-CT-DIVZERO-0003, TC-CT-ORDER-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_DIV_ZERO:stage` | TC_CE_CONST_DIV_ZERO | stage | **covered** | TC-CT-DIVZERO-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_SHIFT:trigger` | TC_CE_CONST_SHIFT | trigger | **covered** | TC-CT-SHIFT-0001, TC-CT-SHIFT-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_SHIFT:no_false_positive` | TC_CE_CONST_SHIFT | no_false_positive | **covered** | TC-TOOL-CT-NOFP-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_SHIFT:position` | TC_CE_CONST_SHIFT | position | **covered** | TC-CT-SHIFT-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_SHIFT:stage` | TC_CE_CONST_SHIFT | stage | **covered** | TC-CT-SHIFT-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FLOAT_INVALID:trigger` | TC_CE_CONST_FLOAT_INVALID | trigger | **covered** | TC-CT-FLOATINVALID-0001, TC-CT-FLOATINVALID-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FLOAT_INVALID:no_false_positive` | TC_CE_CONST_FLOAT_INVALID | no_false_positive | **covered** | TC-TOOL-CT-NOFP-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FLOAT_INVALID:position` | TC_CE_CONST_FLOAT_INVALID | position | **covered** | TC-CT-FLOATINVALID-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FLOAT_INVALID:stage` | TC_CE_CONST_FLOAT_INVALID | stage | **covered** | TC-CT-FLOATINVALID-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FLOAT_UNDERFLOW:trigger` | TC_CE_CONST_FLOAT_UNDERFLOW | trigger | **covered** | TC-CT-FLOATUNDERFLOW-0001, TC-CT-FLOATUNDERFLOW-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FLOAT_UNDERFLOW:no_false_positive` | TC_CE_CONST_FLOAT_UNDERFLOW | no_false_positive | **covered** | TC-TOOL-CT-NOFP-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FLOAT_UNDERFLOW:position` | TC_CE_CONST_FLOAT_UNDERFLOW | position | **covered** | TC-CT-FLOATUNDERFLOW-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_FLOAT_UNDERFLOW:stage` | TC_CE_CONST_FLOAT_UNDERFLOW | stage | **covered** | TC-CT-FLOATUNDERFLOW-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_CAST:trigger` | TC_CE_CONST_CAST | trigger | **covered** | TC-CT-CAST-0001, TC-CT-CAST-0002, TC-CT-CAST-0003, TC-CT-CAST-0004, TC-CT-CAST-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_CAST:no_false_positive` | TC_CE_CONST_CAST | no_false_positive | **covered** | TC-TOOL-CT-NOFP-0006, TC-TOOL-CT-WCAST-0001, TC-TOOL-CT-WCASTVICE-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_CAST:position` | TC_CE_CONST_CAST | position | **covered** | TC-CT-CAST-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_CAST:stage` | TC_CE_CONST_CAST | stage | **covered** | TC-CT-CAST-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_CONST_CAST:w32` | TC_CE_CONST_CAST | w32 | **covered** | TC-CT-CAST-0004 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_CONST_CAST:w64` | TC_CE_CONST_CAST | w64 | **covered** | TC-CT-CAST-0005 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_CE_ASM_TARGET:trigger` | TC_CE_ASM_TARGET | trigger | **covered** | TC-ASM-0017, TC-ASM-0042 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_TARGET:no_false_positive` | TC_CE_ASM_TARGET | no_false_positive | **covered** | TC-ASM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_TARGET:position` | TC_CE_ASM_TARGET | position | **covered** | TC-ASM-0017 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_TARGET:stage` | TC_CE_ASM_TARGET | stage | **covered** | TC-ASM-0017 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_OPERAND:trigger` | TC_CE_ASM_OPERAND | trigger | **covered** | TC-ASM-0018, TC-ASM-0034, TC-ASM-0036, TC-ASM-0047 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_OPERAND:no_false_positive` | TC_CE_ASM_OPERAND | no_false_positive | **covered** | TC-ASM-0004, TC-ASM-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_OPERAND:position` | TC_CE_ASM_OPERAND | position | **covered** | TC-ASM-0018 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_OPERAND:stage` | TC_CE_ASM_OPERAND | stage | **covered** | TC-ASM-0018 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_CLOBBER:trigger` | TC_CE_ASM_CLOBBER | trigger | **covered** | TC-ASM-0019, TC-ASM-0047 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_CLOBBER:no_false_positive` | TC_CE_ASM_CLOBBER | no_false_positive | **covered** | TC-ASM-0007, TC-ASM-0043 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_CLOBBER:position` | TC_CE_ASM_CLOBBER | position | **covered** | TC-ASM-0019 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_CLOBBER:stage` | TC_CE_ASM_CLOBBER | stage | **covered** | TC-ASM-0019 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_LABEL:trigger` | TC_CE_ASM_LABEL | trigger | **covered** | TC-ASM-0020, TC-ASM-0040 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_LABEL:no_false_positive` | TC_CE_ASM_LABEL | no_false_positive | **covered** | TC-ASM-0011 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_LABEL:position` | TC_CE_ASM_LABEL | position | **covered** | TC-ASM-0020 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_LABEL:stage` | TC_CE_ASM_LABEL | stage | **covered** | TC-ASM-0020 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_SYMBOL:trigger` | TC_CE_ASM_SYMBOL | trigger | **covered** | TC-ASM-0038, TC-ASM-0050 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_SYMBOL:no_false_positive` | TC_CE_ASM_SYMBOL | no_false_positive | **covered** | TC-ASM-0038 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_SYMBOL:position` | TC_CE_ASM_SYMBOL | position | **covered** | TC-ASM-0038 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_SYMBOL:stage` | TC_CE_ASM_SYMBOL | stage | **covered** | TC-ASM-0038 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_VM:trigger` | TC_CE_ASM_VM | trigger | **covered** | TC-ASM-0016, TC-ASM-0042 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_VM:no_false_positive` | TC_CE_ASM_VM | no_false_positive | **covered** | TC-ASM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_VM:position` | TC_CE_ASM_VM | position | **covered** | TC-ASM-0016 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_VM:stage` | TC_CE_ASM_VM | stage | **covered** | TC-ASM-0016 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_EFFECT:trigger` | TC_CE_ASM_EFFECT | trigger | **covered** | TC-ASM-0021 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_EFFECT:no_false_positive` | TC_CE_ASM_EFFECT | no_false_positive | **covered** | TC-ASM-0009, TC-ASM-0010 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_EFFECT:position` | TC_CE_ASM_EFFECT | position | **covered** | TC-ASM-0021 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_CE_ASM_EFFECT:stage` | TC_CE_ASM_EFFECT | stage | **covered** | TC-ASM-0021 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_INTEGER_OVERFLOW:trigger` | TC_RE_INTEGER_OVERFLOW | trigger | **covered** | TC-RT-INT-0004, TC-RT-INT-0006, TC-RT-INT-0007, TC-RT-INT-0008, TC-RT-INT-0012, TC-RT-INT-0015, TC-RT-W-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_INTEGER_OVERFLOW:no_false_positive` | TC_RE_INTEGER_OVERFLOW | no_false_positive | **covered** | TC-RT-INT-0001, TC-RT-INT-0002, TC-RT-W-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_INTEGER_OVERFLOW:position` | TC_RE_INTEGER_OVERFLOW | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_INTEGER_OVERFLOW:stage` | TC_RE_INTEGER_OVERFLOW | stage | **covered** | TC-RT-INT-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_INTEGER_OVERFLOW:w32` | TC_RE_INTEGER_OVERFLOW | w32 | **covered** | TC-RT-W-0001 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_INTEGER_OVERFLOW:w64` | TC_RE_INTEGER_OVERFLOW | w64 | **covered** | TC-RT-INT-0004 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_DIV_ZERO:trigger` | TC_RE_DIV_ZERO | trigger | **covered** | TC-RT-INT-0005, TC-RT-INT-0011, TC-RT-FP-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_DIV_ZERO:no_false_positive` | TC_RE_DIV_ZERO | no_false_positive | **covered** | TC-RT-INT-0001, TC-RT-FP-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_DIV_ZERO:position` | TC_RE_DIV_ZERO | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_DIV_ZERO:stage` | TC_RE_DIV_ZERO | stage | **covered** | TC-RT-INT-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NEGATIVE_SHIFT:trigger` | TC_RE_NEGATIVE_SHIFT | trigger | **covered** | TC-RT-INT-0009, TC-RT-INT-0013, TC-RT-INT-0014 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NEGATIVE_SHIFT:no_false_positive` | TC_RE_NEGATIVE_SHIFT | no_false_positive | **covered** | TC-RT-INT-0010 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NEGATIVE_SHIFT:position` | TC_RE_NEGATIVE_SHIFT | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NEGATIVE_SHIFT:stage` | TC_RE_NEGATIVE_SHIFT | stage | **covered** | TC-RT-INT-0009 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_OVERFLOW:trigger` | TC_RE_FLOAT_OVERFLOW | trigger | **covered** | TC-RT-FP-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_OVERFLOW:no_false_positive` | TC_RE_FLOAT_OVERFLOW | no_false_positive | **covered** | TC-RT-FP-0001, TC-RT-FP-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_OVERFLOW:position` | TC_RE_FLOAT_OVERFLOW | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_OVERFLOW:stage` | TC_RE_FLOAT_OVERFLOW | stage | **covered** | TC-RT-FP-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_UNDERFLOW:trigger` | TC_RE_FLOAT_UNDERFLOW | trigger | **covered** | TC-RT-FP-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_UNDERFLOW:no_false_positive` | TC_RE_FLOAT_UNDERFLOW | no_false_positive | **covered** | TC-RT-FP-0007 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_UNDERFLOW:position` | TC_RE_FLOAT_UNDERFLOW | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_UNDERFLOW:stage` | TC_RE_FLOAT_UNDERFLOW | stage | **covered** | TC-RT-FP-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_INVALID:trigger` | TC_RE_FLOAT_INVALID | trigger | **covered** | TC-RT-FP-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_INVALID:no_false_positive` | TC_RE_FLOAT_INVALID | no_false_positive | **covered** | TC-RT-FP-0001, TC-RT-FP-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_INVALID:position` | TC_RE_FLOAT_INVALID | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_FLOAT_INVALID:stage` | TC_RE_FLOAT_INVALID | stage | **covered** | TC-RT-FP-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_CAST_OVERFLOW:trigger` | TC_RE_CAST_OVERFLOW | trigger | **covered** | TC-RT-CONV-0002, TC-RT-CONV-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_CAST_OVERFLOW:no_false_positive` | TC_RE_CAST_OVERFLOW | no_false_positive | **covered** | TC-RT-CONV-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_CAST_OVERFLOW:position` | TC_RE_CAST_OVERFLOW | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_CAST_OVERFLOW:stage` | TC_RE_CAST_OVERFLOW | stage | **covered** | TC-RT-CONV-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_CAST_OVERFLOW:w32` | TC_RE_CAST_OVERFLOW | w32 | **covered** | TC-RT-CONV-0004 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_CAST_OVERFLOW:w64` | TC_RE_CAST_OVERFLOW | w64 | **covered** | TC-RT-CONV-0002 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_NULL_POINTER:trigger` | TC_RE_NULL_POINTER | trigger | **covered** | TC-RT-MEM-0005, TC-RT-MEM-0006, TC-RT-MEM-0007, TC-RT-MEM-0012, TC-RT-MEM-0015, TC-RT-MEM-0016, TC-RT-MEM-0017 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NULL_POINTER:no_false_positive` | TC_RE_NULL_POINTER | no_false_positive | **covered** | TC-RT-MEM-0001, TC-RT-MEM-0010 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NULL_POINTER:position` | TC_RE_NULL_POINTER | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NULL_POINTER:stage` | TC_RE_NULL_POINTER | stage | **covered** | TC-RT-MEM-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_PTRDIFF_OVERFLOW:trigger` | TC_RE_PTRDIFF_OVERFLOW | trigger | **covered** | TC-RT-MEM-0011, TC-RT-MEM-0013 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_PTRDIFF_OVERFLOW:no_false_positive` | TC_RE_PTRDIFF_OVERFLOW | no_false_positive | **covered** | TC-RT-MEM-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_PTRDIFF_OVERFLOW:position` | TC_RE_PTRDIFF_OVERFLOW | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_PTRDIFF_OVERFLOW:stage` | TC_RE_PTRDIFF_OVERFLOW | stage | **covered** | TC-RT-MEM-0011 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_PTRDIFF_OVERFLOW:w32` | TC_RE_PTRDIFF_OVERFLOW | w32 | **covered** | TC-RT-MEM-0013 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_PTRDIFF_OVERFLOW:w64` | TC_RE_PTRDIFF_OVERFLOW | w64 | **covered** | TC-RT-MEM-0011 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_WRITE_PROTECTED:trigger` | TC_RE_WRITE_PROTECTED | trigger | **covered** | TC-RT-MEM-0009 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_WRITE_PROTECTED:no_false_positive` | TC_RE_WRITE_PROTECTED | no_false_positive | **covered** | TC-RT-MEM-0001, TC-RT-MEM-0010 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_WRITE_PROTECTED:position` | TC_RE_WRITE_PROTECTED | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_WRITE_PROTECTED:stage` | TC_RE_WRITE_PROTECTED | stage | **covered** | TC-RT-MEM-0009 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_ADDR_UNAVAILABLE:trigger` | TC_RE_ADDR_UNAVAILABLE | trigger | **covered** | TC-RT-MEM-0008, TC-RT-MEM-0014, TC-RT-DEV-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_ADDR_UNAVAILABLE:no_false_positive` | TC_RE_ADDR_UNAVAILABLE | no_false_positive | **covered** | TC-RT-MEM-0001, TC-RT-MEM-0010 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_ADDR_UNAVAILABLE:position` | TC_RE_ADDR_UNAVAILABLE | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_ADDR_UNAVAILABLE:stage` | TC_RE_ADDR_UNAVAILABLE | stage | **covered** | TC-RT-MEM-0008 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_ADDR_UNAVAILABLE:w32` | TC_RE_ADDR_UNAVAILABLE | w32 | **covered** | TC-RT-MEM-0014 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_ADDR_UNAVAILABLE:w64` | TC_RE_ADDR_UNAVAILABLE | w64 | **covered** | TC-RT-MEM-0008 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_STACK_OVERFLOW:trigger` | TC_RE_STACK_OVERFLOW | trigger | **covered** | TC-RT-CALL-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_STACK_OVERFLOW:no_false_positive` | TC_RE_STACK_OVERFLOW | no_false_positive | **covered** | TC-RT-CALL-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_STACK_OVERFLOW:position` | TC_RE_STACK_OVERFLOW | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_STACK_OVERFLOW:stage` | TC_RE_STACK_OVERFLOW | stage | **covered** | TC-RT-CALL-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NULL_FUNCTION_POINTER:trigger` | TC_RE_NULL_FUNCTION_POINTER | trigger | **covered** | TC-RT-CALL-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NULL_FUNCTION_POINTER:no_false_positive` | TC_RE_NULL_FUNCTION_POINTER | no_false_positive | **covered** | TC-RT-CALL-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NULL_FUNCTION_POINTER:position` | TC_RE_NULL_FUNCTION_POINTER | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_NULL_FUNCTION_POINTER:stage` | TC_RE_NULL_FUNCTION_POINTER | stage | **covered** | TC-RT-CALL-0004 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_IO:trigger` | TC_RE_IO | trigger | **covered** | TC-RT-IO-0003, TC-RT-IO-0004, TC-RT-IO-0005 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_IO:no_false_positive` | TC_RE_IO | no_false_positive | **covered** | TC-RT-IO-0001, TC-RT-IO-0002, TC-RT-IO-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_IO:position` | TC_RE_IO | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_IO:stage` | TC_RE_IO | stage | **covered** | TC-RT-IO-0003 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_IO:w32` | TC_RE_IO | w32 | **covered** | TC-RT-IO-0005 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_IO:w64` | TC_RE_IO | w64 | **covered** | TC-RT-IO-0003 | standard §14.2.2 word-size instantiation; test plan §3.6 |
| `code:TC_RE_TRAP:trigger` | TC_RE_TRAP | trigger | **covered** | TC-RT-CTRL-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_TRAP:no_false_positive` | TC_RE_TRAP | no_false_positive | **covered** | TC-RT-INT-0001 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_TRAP:position` | TC_RE_TRAP | position | **covered** | TC-UNIT-VM-0006 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |
| `code:TC_RE_TRAP:stage` | TC_RE_TRAP | stage | **covered** | TC-RT-CTRL-0002 | §13.3 trigger/print name/stage; §13.5.1 position; test plan §3.6 |

### Opcode (`opcode`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `opcode:add:normal` | add | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:add:static_error` | add | static_error | **covered** | TC-SEM-OPC-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:add:trap` | add | trap | **covered** | TC-RT-INT-0004 | standard §6.2 trap column; test plan §3.6 |
| `opcode:add.wrap:normal` | add.wrap | normal | **covered** | TC-RT-INT-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:add.wrap:static_error` | add.wrap | static_error | **covered** | TC-SEM-OPC-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:add.ieee:normal` | add.ieee | normal | **covered** | TC-RT-FP-0006 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:add.ieee:static_error` | add.ieee | static_error | **covered** | TC-SEM-OPC-0003 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:sub:normal` | sub | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:sub:static_error` | sub | static_error | **covered** | TC-SEM-OPC-0004 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:sub:trap` | sub | trap | **covered** | TC-RT-INT-0015 | standard §6.2 trap column; test plan §3.6 |
| `opcode:sub.wrap:normal` | sub.wrap | normal | **covered** | TC-RT-INT-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:sub.wrap:static_error` | sub.wrap | static_error | **covered** | TC-SEM-OPC-0005 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:sub.wrap:trap` | sub.wrap | trap | **covered** | TC-RT-INT-0002 | standard §6.2 trap column; test plan §3.6 |
| `opcode:sub.ieee:normal` | sub.ieee | normal | **covered** | TC-RT-FP-0006 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:sub.ieee:static_error` | sub.ieee | static_error | **covered** | TC-SEM-OPC-0006 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:sub.ieee:trap` | sub.ieee | trap | **covered** | TC-RT-FP-0006 | standard §6.2 trap column; test plan §3.6 |
| `opcode:mul:normal` | mul | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mul:static_error` | mul | static_error | **covered** | TC-SEM-OPC-0007 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mul:trap` | mul | trap | **covered** | TC-RT-INT-0012 | standard §6.2 trap column; test plan §3.6 |
| `opcode:mul.wrap:normal` | mul.wrap | normal | **covered** | TC-RT-INT-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mul.wrap:static_error` | mul.wrap | static_error | **covered** | TC-SEM-OPC-0008 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mul.wrap:trap` | mul.wrap | trap | **covered** | TC-RT-INT-0002 | standard §6.2 trap column; test plan §3.6 |
| `opcode:mul.ieee:normal` | mul.ieee | normal | **covered** | TC-RT-FP-0006 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mul.ieee:static_error` | mul.ieee | static_error | **covered** | TC-SEM-OPC-0009 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mul.ieee:trap` | mul.ieee | trap | **covered** | TC-RT-FP-0006 | standard §6.2 trap column; test plan §3.6 |
| `opcode:div:normal` | div | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:div:static_error` | div | static_error | **covered** | TC-SEM-OPC-0010 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:div:trap` | div | trap | **covered** | TC-RT-INT-0005 | standard §6.2 trap column; test plan §3.6 |
| `opcode:div.ieee:normal` | div.ieee | normal | **covered** | TC-RT-FP-0006 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:div.ieee:static_error` | div.ieee | static_error | **covered** | TC-SEM-OPC-0011 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mod:normal` | mod | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mod:static_error` | mod | static_error | **covered** | TC-SEM-OPC-0012 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mod:trap` | mod | trap | **covered** | TC-RT-INT-0011 | standard §6.2 trap column; test plan §3.6 |
| `opcode:mod.ieee:normal` | mod.ieee | normal | **covered** | TC-RT-FP-0006 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:mod.ieee:static_error` | mod.ieee | static_error | **covered** | TC-SEM-OPC-0013 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:neg:normal` | neg | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:neg:static_error` | neg | static_error | **covered** | TC-SEM-OPC-0014 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:neg:trap` | neg | trap | **covered** | TC-RT-INT-0007 | standard §6.2 trap column; test plan §3.6 |
| `opcode:neg.wrap:normal` | neg.wrap | normal | **covered** | TC-RT-INT-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:neg.wrap:static_error` | neg.wrap | static_error | **covered** | TC-SEM-OPC-0015 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:abs:normal` | abs | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:abs:static_error` | abs | static_error | **covered** | TC-SEM-OPC-0016 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:abs:trap` | abs | trap | **covered** | TC-RT-INT-0008 | standard §6.2 trap column; test plan §3.6 |
| `opcode:shl:normal` | shl | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:shl:static_error` | shl | static_error | **covered** | TC-SEM-OPC-0017 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:shl:trap` | shl | trap | **covered** | TC-RT-INT-0009 | standard §6.2 trap column; test plan §3.6 |
| `opcode:shl.wrap:normal` | shl.wrap | normal | **covered** | TC-RT-INT-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:shl.wrap:static_error` | shl.wrap | static_error | **covered** | TC-SEM-OPC-0018 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:shl.wrap:trap` | shl.wrap | trap | **covered** | TC-RT-INT-0013 | standard §6.2 trap column; test plan §3.6 |
| `opcode:shr:normal` | shr | normal | **covered** | TC-RT-INT-0010 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:shr:static_error` | shr | static_error | **covered** | TC-SEM-OPC-0019 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:shr:trap` | shr | trap | **covered** | TC-RT-INT-0014 | standard §6.2 trap column; test plan §3.6 |
| `opcode:and:normal` | and | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:and:static_error` | and | static_error | **covered** | TC-SEM-OPC-0020 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:or:normal` | or | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:or:static_error` | or | static_error | **covered** | TC-SEM-OPC-0021 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:xor:normal` | xor | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:xor:static_error` | xor | static_error | **covered** | TC-SEM-OPC-0022 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:not:normal` | not | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:not:static_error` | not | static_error | **covered** | TC-SEM-OPC-0023 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:eq:normal` | eq | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:eq:static_error` | eq | static_error | **covered** | TC-SEM-OPC-0024 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ne:normal` | ne | normal | **covered** | TC-RT-FP-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ne:static_error` | ne | static_error | **covered** | TC-SEM-OPC-0025 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:lt:normal` | lt | normal | **covered** | TC-RT-INT-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:lt:static_error` | lt | static_error | **covered** | TC-SEM-OPC-0026 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:le:normal` | le | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:le:static_error` | le | static_error | **covered** | TC-SEM-OPC-0027 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:gt:normal` | gt | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:gt:static_error` | gt | static_error | **covered** | TC-SEM-OPC-0028 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ge:normal` | ge | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ge:static_error` | ge | static_error | **covered** | TC-SEM-OPC-0029 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:cast:normal` | cast | normal | **covered** | TC-RT-CONV-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:cast:static_error` | cast | static_error | **covered** | TC-SEM-OPC-0030 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:cast:trap` | cast | trap | **covered** | TC-RT-CONV-0002 | standard §6.2 trap column; test plan §3.6 |
| `opcode:trunc:normal` | trunc | normal | **covered** | TC-RT-CONV-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:trunc:static_error` | trunc | static_error | **covered** | TC-SEM-OPC-0031 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:bitcast:normal` | bitcast | normal | **covered** | TC-RT-CONV-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:bitcast:static_error` | bitcast | static_error | **covered** | TC-SEM-OPC-0032 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:load:normal` | load | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:load:static_error` | load | static_error | **covered** | TC-SEM-OPC-0033 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:load:trap` | load | trap | **covered** | TC-RT-MEM-0005 | standard §6.2 trap column; test plan §3.6 |
| `opcode:load.volatile:normal` | load.volatile | normal | **covered** | TC-RT-MEM-0010 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:load.volatile:static_error` | load.volatile | static_error | **covered** | TC-SEM-OPC-0034 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:load.volatile:trap` | load.volatile | trap | **covered** | TC-RT-MEM-0016 | standard §6.2 trap column; test plan §3.6 |
| `opcode:store:normal` | store | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:store:static_error` | store | static_error | **covered** | TC-SEM-OPC-0035 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:store:trap` | store | trap | **covered** | TC-RT-MEM-0006 | standard §6.2 trap column; test plan §3.6 |
| `opcode:store.volatile:normal` | store.volatile | normal | **covered** | TC-RT-MEM-0010 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:store.volatile:static_error` | store.volatile | static_error | **covered** | TC-SEM-OPC-0036 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:store.volatile:trap` | store.volatile | trap | **covered** | TC-RT-MEM-0015 | standard §6.2 trap column; test plan §3.6 |
| `opcode:memmove:normal` | memmove | normal | **covered** | TC-RT-MEM-0004 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:memmove:static_error` | memmove | static_error | **covered** | TC-SEM-OPC-0037 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:memmove:trap` | memmove | trap | **covered** | TC-RT-MEM-0007 | standard §6.2 trap column; test plan §3.6 |
| `opcode:addr:normal` | addr | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:addr:static_error` | addr | static_error | **covered** | TC-SEM-OPC-0038 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptradd:normal` | ptradd | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptradd:static_error` | ptradd | static_error | **covered** | TC-SEM-OPC-0039 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptradd:trap` | ptradd | trap | **covered** | TC-RT-MEM-0012 | standard §6.2 trap column; test plan §3.6 |
| `opcode:ptrsub:normal` | ptrsub | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrsub:static_error` | ptrsub | static_error | **covered** | TC-SEM-OPC-0040 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrsub:trap` | ptrsub | trap | **covered** | TC-RT-MEM-0017 | standard §6.2 trap column; test plan §3.6 |
| `opcode:ptrdiff:normal` | ptrdiff | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrdiff:static_error` | ptrdiff | static_error | **covered** | TC-SEM-OPC-0041 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrdiff:trap` | ptrdiff | trap | **covered** | TC-RT-MEM-0011 | standard §6.2 trap column; test plan §3.6 |
| `opcode:ptreq:normal` | ptreq | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptreq:static_error` | ptreq | static_error | **covered** | TC-SEM-OPC-0042 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrne:normal` | ptrne | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrne:static_error` | ptrne | static_error | **covered** | TC-SEM-OPC-0043 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrlt:normal` | ptrlt | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrlt:static_error` | ptrlt | static_error | **covered** | TC-SEM-OPC-0044 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrle:normal` | ptrle | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrle:static_error` | ptrle | static_error | **covered** | TC-SEM-OPC-0045 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrgt:normal` | ptrgt | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrgt:static_error` | ptrgt | static_error | **covered** | TC-SEM-OPC-0046 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrge:normal` | ptrge | normal | **covered** | TC-RT-MEM-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:ptrge:static_error` | ptrge | static_error | **covered** | TC-SEM-OPC-0047 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:sizeof:normal` | sizeof | normal | **covered** | TC-RT-SIZEOF-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:sizeof:static_error` | sizeof | static_error | **covered** | TC-SEM-OPC-0048 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:funcaddr:normal` | funcaddr | normal | **covered** | TC-RT-CALL-0003 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:funcaddr:static_error` | funcaddr | static_error | **covered** | TC-SEM-OPC-0049 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:call:normal` | call | normal | **covered** | TC-RT-CALL-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:call:static_error` | call | static_error | **covered** | TC-SEM-OPC-0050 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:call:trap` | call | trap | **covered** | TC-RT-CALL-0002 | standard §6.2 trap column; test plan §3.6 |
| `opcode:call_indirect:normal` | call_indirect | normal | **covered** | TC-RT-CALL-0003 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:call_indirect:static_error` | call_indirect | static_error | **covered** | TC-SEM-OPC-0051 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:call_indirect:trap` | call_indirect | trap | **covered** | TC-RT-CALL-0004 | standard §6.2 trap column; test plan §3.6 |
| `opcode:funceq:normal` | funceq | normal | **covered** | TC-RT-CALL-0003 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:funceq:static_error` | funceq | static_error | **covered** | TC-SEM-OPC-0052 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:funcne:normal` | funcne | normal | **covered** | TC-RT-CALL-0003 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:funcne:static_error` | funcne | static_error | **covered** | TC-SEM-OPC-0053 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:make:normal` | make | normal | **covered** | TC-RT-MEM-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:make:static_error` | make | static_error | **covered** | TC-SEM-OPC-0054 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:copy:normal` | copy | normal | **covered** | TC-RT-MEM-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:copy:static_error` | copy | static_error | **covered** | TC-SEM-OPC-0055 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:br:normal` | br | normal | **covered** | TC-RT-CTRL-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:br:static_error` | br | static_error | **covered** | TC-SEM-OPC-0056 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:br_if:normal` | br_if | normal | **covered** | TC-RT-CTRL-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:br_if:static_error` | br_if | static_error | **covered** | TC-SEM-OPC-0057 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:switch:normal` | switch | normal | **covered** | TC-RT-CTRL-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:switch:static_error` | switch | static_error | **covered** | TC-SEM-OPC-0058 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:return:normal` | return | normal | **covered** | TC-RT-CALL-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:return:static_error` | return | static_error | **covered** | TC-SEM-OPC-0059 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:trap:normal` | trap | normal | **covered** | TC-RT-CTRL-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:trap:static_error` | trap | static_error | **covered** | TC-SEM-OPC-0060 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:trap:trap` | trap | trap | **covered** | TC-RT-CTRL-0002 | standard §6.2 trap column; test plan §3.6 |
| `opcode:read:normal` | read | normal | **covered** | TC-RT-IO-0002 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:read:static_error` | read | static_error | **covered** | TC-SEM-OPC-0061 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:read:trap` | read | trap | **covered** | TC-RT-IO-0003 | standard §6.2 trap column; test plan §3.6 |
| `opcode:write:normal` | write | normal | **covered** | TC-RT-IO-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:write:static_error` | write | static_error | **covered** | TC-SEM-OPC-0062 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:write:trap` | write | trap | **covered** | TC-UNIT-VM-0006 | standard §6.2 trap column; test plan §3.6 |
| `opcode:writeln:normal` | writeln | normal | **covered** | TC-RT-IO-0001 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:writeln:static_error` | writeln | static_error | **covered** | TC-SEM-OPC-0063 | standard §6.2, design §3.2; test plan §3.6 |
| `opcode:writeln:trap` | writeln | trap | **covered** | TC-UNIT-VM-0006 | standard §6.2 trap column; test plan §3.6 |

### Design §12 item (`design12`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `design12:01:suite_mapping` | 1. VM↔AOT 差分 | suite_mapping | **covered** | TC-DIFF-A64-0001, TC-DIFF-A64-0002, TC-DIFF-A64-0003, TC-DIFF-A64-0004, TC-DIFF-A64-0005, TC-DIFF-A64-0006, TC-DIFF-A64-0007, TC-DIFF-A64-0008, TC-DIFF-A64-0009, TC-DIFF-A64-0010, TC-DIFF-A64-0011, TC-DIFF-A64-0012, TC-DIFF-A64-0013, TC-DIFF-A64-0014, TC-DIFF-A64-0015, TC-DIFF-A64-0016, TC-DIFF-A64-0017, TC-DIFF-A64-0018, TC-DIFF-A64-0019, TC-DIFF-A64-0020, TC-DIFF-A64-0021, TC-DIFF-A64-0022, TC-DIFF-A64-0023, TC-DIFF-A64-0024, TC-DIFF-A64-0025, TC-DIFF-A64-0026, TC-DIFF-A64-0027, TC-DIFF-A64-0028, TC-DIFF-A64-0029, TC-DIFF-A64-0030, TC-DIFF-A64-0031, TC-DIFF-A64-0032, TC-DIFF-A64-0033, TC-DIFF-A64-0035, TC-DIFF-A64-0036, TC-DIFF-A64-0037, TC-DIFF-A64-0038, TC-DIFF-A64-0039, TC-DIFF-A64-0040, TC-DIFF-A64-0041, TC-DIFF-A64-0042, TC-DIFF-A64-0043, TC-DIFF-A64-0044, TC-DIFF-A64-0045, TC-DIFF-A64-0046, TC-DIFF-A64-0047, TC-DIFF-A64-0048, TC-DIFF-A64-0049, TC-DIFF-A64-0050, TC-DIFF-A64-0051, TC-DIFF-A64-0052, TC-DIFF-A64-0053, TC-DIFF-A64-0054, TC-DIFF-A64-0055, TC-DIFF-A64-0056, TC-DIFF-A64-0057, TC-DIFF-A64-0058, TC-DIFF-S8-0001, TC-DIFF-S8-0021, TC-ARM32-S9-0001, TC-RISCV32-S10-0001, TC-LT-S10-0001, TC-FSCALE-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:01:gate_case` | 1. VM↔AOT 差分 | gate_case | **covered** | TC-DIFF-A64-0001, TC-DIFF-S8-0001, TC-ARM32-S9-0001, TC-RISCV32-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:02:suite_mapping` | 2. 标准 §13.4 八项一致性 | suite_mapping | **covered** | TC-CON-S8-0001, TC-CON-S8-0002, TC-CON-S8-0003, TC-CON-S8-0004, TC-CON-S8-0005, TC-CON-S8-0006, TC-CON-S8-0007, TC-CON-S8-0008 | design §12, test plan §3.6/§8.2 |
| `design12:02:gate_case` | 2. 标准 §13.4 八项一致性 | gate_case | **covered** | TC-CON-S8-0001, TC-CON-S8-0005 | design §12, test plan §3.6/§8.2 |
| `design12:03:suite_mapping` | 3. golden 向量 | suite_mapping | **covered** | TC-RT-GOLD-0001, TC-RT-GOLD-0002, TC-RT-GOLD-0101, TC-RT-GOLD-0102 | design §12, test plan §3.6/§8.2 |
| `design12:03:gate_case` | 3. golden 向量 | gate_case | **covered** | TC-RT-GOLD-0001, TC-RT-GOLD-0102 | design §12, test plan §3.6/§8.2 |
| `design12:04:suite_mapping` | 4. freestanding 编译门禁 | suite_mapping | **covered** | TC-ART-S8-0001, TC-PLAT-S9-0001, TC-ARM32-S9-0001, TC-RISCV32-S10-0001, TC-RISCV32-S10-0002, TC-FSCALE-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:04:gate_case` | 4. freestanding 编译门禁 | gate_case | **covered** | TC-ART-S8-0001, TC-PLAT-S9-0001, TC-RISCV32-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:05:suite_mapping` | 5. checked build | suite_mapping | **covered** | TC-UNIT-VM-0006, TC-CHK-S8-0001, TC-CHK-S8-0003, TC-CHK-S8-0005, TC-CHK-S8-0006, TC-CHK-S8-0008, TC-CHK-S8-0011 | design §12, test plan §3.6/§8.2 |
| `design12:05:gate_case` | 5. checked build | gate_case | **covered** | TC-UNIT-VM-0006, TC-CHK-S8-0001, TC-CHK-S8-0012 | design §12, test plan §3.6/§8.2 |
| `design12:06:suite_mapping` | 6. 32/64 静态矩阵 | suite_mapping | **covered** | TC-SEM-CONV-0010, TC-TOOL-SEM-0009, TC-PROF-S9-0001, TC-RISCV32-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:06:gate_case` | 6. 32/64 静态矩阵 | gate_case | **covered** | TC-SEM-CONV-0001, TC-SEM-LAYOUT-0001, TC-PROF-S9-0001, TC-RISCV32-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:07:suite_mapping` | 7. ABI/调用 | suite_mapping | **covered** | TC-AOT-ABI-0001, TC-AOT-ABI-0002, TC-AOT-ABI-0003, TC-AOT-ABI-0004, TC-AOT-ABI-0005, TC-AOT-ABI-0006, TC-AOT-ABI-0007, TC-AOT-ABI-0008, TC-AOT-ABI-0009, TC-ABI-S8-0001, TC-ABI-S8-0002, TC-ABI-S8-0004, TC-ABI-S8-0005, TC-ABI-S8-0006, TC-ABI-S8-0008, TC-ABI-S8-0010, TC-ABI-S9-0010, TC-ARM32-S9-0006, TC-ARM32-S9-0007, TC-ARM32-S9-0008, TC-ARM32-S9-0009, TC-ARM32-S9-0010, TC-ABI-S10-0001, TC-ABI-S10-0002, TC-ABI-FUZZ-S10-0001, TC-RISCV32-S10-0001, TC-RISCV32-S10-0003 | design §12, test plan §3.6/§8.2 |
| `design12:07:gate_case` | 7. ABI/调用 | gate_case | **covered** | TC-AOT-ABI-0001, TC-ABI-S8-0001, TC-ABI-S8-0006, TC-ABI-S8-0010, TC-ABI-S9-0010, TC-ARM32-S9-0008, TC-ABI-S10-0001, TC-ABI-S10-0002, TC-ABI-FUZZ-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:08:suite_mapping` | 8. 对象/内存 | suite_mapping | **covered** | TC-RT-MEM-0001, TC-RT-MEM-0002, TC-RT-MEM-0004, TC-DIFF-S8-0015, TC-DIFF-S8-0016, TC-DIFF-S8-0017, TC-CHK-S8-0003 | design §12, test plan §3.6/§8.2 |
| `design12:08:gate_case` | 8. 对象/内存 | gate_case | **covered** | TC-RT-MEM-0004, TC-RT-MEM-0011, TC-DIFF-S8-0015, TC-DIFF-S8-0016 | design §12, test plan §3.6/§8.2 |
| `design12:09:suite_mapping` | 9. 诊断/语法 | suite_mapping | **covered** | TC-SEM-TYPE-0001, TC-SEM-CALL-0101, TC-SEM-CFG-0016 | design §12, test plan §3.6/§8.2 |
| `design12:09:gate_case` | 9. 诊断/语法 | gate_case | **covered** | TC-IMP-0001, TC-SEM-MODE-0001, TC-SEM-CALL-0107, TC-SEM-CFG-0004 | design §12, test plan §3.6/§8.2 |
| `design12:10:suite_mapping` | 10. `@fast_math` | suite_mapping | **covered** | TC-DIFF-S8-0022 | design §12, test plan §3.6/§8.2 |
| `design12:10:gate_case` | 10. `@fast_math` | gate_case | **covered** | TC-DIFF-S8-0022 | design §12, test plan §3.6/§8.2 |
| `design12:11:suite_mapping` | 11. IR 形态 | suite_mapping | **covered** | TC-UNIT-IR-0001, TC-UNIT-IR-0002, TC-UNIT-IR-0003, TC-UNIT-IR-0004, TC-UNIT-IR-0009, TC-UNIT-IR-0010 | design §12, test plan §3.6/§8.2 |
| `design12:11:gate_case` | 11. IR 形态 | gate_case | **covered** | TC-UNIT-IR-0001, TC-UNIT-IR-0005 | design §12, test plan §3.6/§8.2 |
| `design12:12:suite_mapping` | 12. const/静态初值 | suite_mapping | **covered** | TC-UNIT-CT-0001, TC-CT-STATIC-0001, TC-TOOL-CT-MAKE-0001, TC-TOOL-CT-STATIC-0001, TC-DIFF-S8-0020, TC-DIFF-S8-0021 | design §12, test plan §3.6/§8.2 |
| `design12:12:gate_case` | 12. const/静态初值 | gate_case | **covered** | TC-CT-STATIC-0001, TC-UNIT-IR-0003, TC-UNIT-CT-0001, TC-DIFF-S8-0020 | design §12, test plan §3.6/§8.2 |
| `design12:13:suite_mapping` | 13. 类型表/模块实例 | suite_mapping | **covered** | TC-UNIT-MODULE-0001, TC-UNIT-IR-0001, TC-UNIT-IR-0004, TC-UNIT-IR-0008 | design §12, test plan §3.6/§8.2 |
| `design12:13:gate_case` | 13. 类型表/模块实例 | gate_case | **covered** | TC-TOOL-SEM-0006, TC-UNIT-IR-0001, TC-TOOL-CT-CHAIN-0001 | design §12, test plan §3.6/§8.2 |
| `design12:14:suite_mapping` | 14. 退出/设备/输入 | suite_mapping | **covered** | TC-RT-DEV-0001, TC-RT-IO-0002, TC-UNIT-VM-0006, TC-CHK-S8-0008, TC-CHK-S8-0013, TC-PLAT-S9-0001, TC-ARM32-S9-0021, TC-RISCV32-S10-0001, TC-RISCV32-S10-0002, TC-CHK-S10-0001, TC-LT-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:14:gate_case` | 14. 退出/设备/输入 | gate_case | **covered** | TC-RT-DEV-0001, TC-RT-IO-0003, TC-RT-IO-0004, TC-CHK-S8-0008, TC-CHK-S8-0013, TC-PLAT-S9-0001, TC-RISCV32-S10-0001, TC-RISCV32-S10-0002, TC-CHK-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:15:suite_mapping` | 15. 零 pass | suite_mapping | **covered** | TC-RT-OPT-0001, TC-DET-S7-0001, TC-DET-S8-0001, TC-DET-S9-0001, TC-DET-S10-0001, TC-REL-S10-0001 | design §12, test plan §3.6/§8.2 |
| `design12:15:gate_case` | 15. 零 pass | gate_case | **covered** | TC-RT-OPT-0001, TC-DET-S7-0001, TC-DET-S8-0001, TC-DET-S9-0001, TC-DET-S10-0001 | design §12, test plan §3.6/§8.2 |

### First-diagnostic rule (§13.2) (`first_diag_rule`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `first_diag_rule:01:combination_case` | 1. 阶段优先 | combination_case | **covered** | TC-L0-DIAG-0009, TC-UNIT-ORDER-0001 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:02:combination_case` | 2. 模块遍历顺序 | combination_case | **covered** | TC-L0-DIAG-0009, TC-SEM-CFG-0004 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:03:combination_case` | 3. 同模块源序 | combination_case | **covered** | TC-L0-DIAG-0009, TC-UNIT-ORDER-0002, TC-UNIT-ORDER-0003, TC-SEM-CFG-0003, TC-SEM-CFG-0022, TC-SEM-CFG-0023, TC-SEM-CFG-0024, TC-SEM-CFG-0029 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:04:combination_case` | 4. 同位置全局排序 | combination_case | **covered** | TC-L0-DIAG-0009, TC-SYN-END-0001, TC-SYN-VAR-0001 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:05:combination_case` | 5. 条款内顺序优先 | combination_case | **covered** | TC-L0-DIAG-0006 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:06:combination_case` | 6. 布局诊断归属 SEM | combination_case | **covered** | TC-SEM-LAYOUT-0001 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:07:combination_case` | 7. 遍历无关 | combination_case | **covered** | TC-UNIT-MODULE-0001, TC-TOOL-SEM-0006, TC-SEM-CFG-0003, TC-SEM-DI-0002, TC-SEM-CFG-0024 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:08:combination_case` | 8. 编译输入身份 | combination_case | **covered** | TC-SEM-CONV-0010, TC-SEM-CONV-0011 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:09:combination_case` | 9. 操作数内部优先 | combination_case | **covered** | TC-L0-DIAG-0001, TC-SEM-CFG-0016, TC-SEM-CFG-0017 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:10:combination_case` | 10. call/make 参数顺序 | combination_case | **covered** | TC-L0-DIAG-0003, TC-L0-DIAG-0004, TC-L0-DIAG-0007, TC-SEM-CALL-0101, TC-SEM-CALL-0105, TC-SEM-CALL-0106, TC-SEM-CALL-0107 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:11:combination_case` | 11. asm 构造内顺序 | combination_case | **covered** | TC-ASM-0042, TC-ASM-0050 | standard §13.2, test plan §3.6/§6.1 |
| `first_diag_rule:12:combination_case` | 12. 条件编译构造内顺序 | combination_case | **uncovered** | — | standard §13.2, test plan §3.6/§6.1 |

### Same-position code priority (`same_site_priority`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `same_site_priority:SAFE_VIOLATION_OVER_UNSAFE:priority` | SAFE_VIOLATION over UNSAFE_*/FAST_CALL | priority | **covered** | TC-L0-DIAG-0002, TC-SEM-SAFE-0114, TC-SEM-CALL-0111 | standard §13.3 SAFE_VIOLATION trigger; §10.1/§10.3; test plan §3.6/§6.1 |
| `same_site_priority:CALL_ARGUMENT_ORDER:priority` | call argument order | priority | **covered** | TC-L0-DIAG-0003, TC-SEM-CALL-0101, TC-SEM-CALL-0105 | standard §13.2 #10; test plan §3.6/§6.1 |
| `same_site_priority:MAKE_FIELD_ORDER:priority` | make field order | priority | **covered** | TC-L0-DIAG-0004 | standard §13.2 #10; test plan §3.6/§6.1 |
| `same_site_priority:CALL_SAFETY_FIRST:priority` | call safety before arguments | priority | **covered** | TC-L0-DIAG-0005, TC-SEM-CALL-0107, TC-SEM-CALL-0124, TC-SEM-CALL-0126 | standard §9.8.2/§13.2 #9 exception; test plan §3.6/§6.1 |
| `same_site_priority:NEGATIVE_SHIFT_BEFORE_OVERFLOW:priority` | negative shift before shl overflow | priority | **covered** | TC-L0-DIAG-0006 | standard §13.2 #5; test plan §3.6/§6.1 |

### 32/64 flip (`flip32_64`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `flip32_64:01:w32` | `isize`/`usize` 宽度 | w32 | **covered** | TC-UNIT-LAYOUT-0001@w32 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:01:w64` | `isize`/`usize` 宽度 | w64 | **covered** | TC-UNIT-LAYOUT-0001@w64 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:02:w32` | `ptr<T>`/`fnptr` 宽度 | w32 | **covered** | TC-UNIT-LAYOUT-0001@w32 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:02:w64` | `ptr<T>`/`fnptr` 宽度 | w64 | **covered** | TC-UNIT-LAYOUT-0001@w64 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:03:w32` | sizeof isize`/`usize`/`ptr`/`fnptr | w32 | **covered** | TC-UNIT-LAYOUT-0001@w32 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:03:w64` | sizeof isize`/`usize`/`ptr`/`fnptr | w64 | **covered** | TC-UNIT-LAYOUT-0001@w64 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:04:w32` | `ptrdiff` 结果 | w32 | **covered** | TC-TOOL-SEM-0013 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:04:w64` | `ptrdiff` 结果 | w64 | **covered** | TC-TOOL-SEM-0014 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:05:w32` | bitcast ptr<T> ↔ int` / `bitcast fnptr<sig> ↔ int | w32 | **covered** | TC-TOOL-SEM-0015 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:05:w64` | bitcast ptr<T> ↔ int` / `bitcast fnptr<sig> ↔ int | w64 | **covered** | TC-TOOL-SEM-0002 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:06:w32` | bitcast isize ↔ int32 | w32 | **covered** | TC-SEM-CONV-0010 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:06:w64` | bitcast isize ↔ int32 | w64 | **covered** | TC-SEM-CONV-0001 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:07:w32` | bitcast isize ↔ int64 | w32 | **covered** | TC-SEM-CONV-0003 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:07:w64` | bitcast isize ↔ int64 | w64 | **covered** | TC-SEM-CONV-0011 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:08:w32` | bitcast usize ↔ uint32 | w32 | **covered** | TC-SEM-CONV-0012 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:08:w64` | bitcast usize ↔ uint32 | w64 | **covered** | TC-SEM-CONV-0004 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:09:w32` | bitcast usize ↔ uint64 | w32 | **covered** | TC-SEM-CONV-0005 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:09:w64` | bitcast usize ↔ uint64 | w64 | **covered** | TC-SEM-CONV-0013 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:10:w32` | trunc isize, int64 | w32 | **covered** | TC-SEM-CONV-0014 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:10:w64` | trunc isize, int64 | w64 | **covered** | TC-SEM-CONV-0006 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:11:w32` | trunc int32, isize | w32 | **covered** | TC-SEM-CONV-0007 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:11:w64` | trunc int32, isize | w64 | **covered** | TC-SEM-CONV-0015 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:12:w32` | trunc usize, int64 | w32 | **covered** | TC-SEM-CONV-0016 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:12:w64` | trunc usize, int64 | w64 | **covered** | TC-SEM-CONV-0008 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:13:w32` | trunc int32, usize | w32 | **covered** | TC-SEM-CONV-0009 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:13:w64` | trunc int32, usize | w64 | **covered** | TC-SEM-CONV-0017 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:14:w32` | `isize`/`usize` 字面量范围 | w32 | **covered** | TC-SEM-LIT-0100, TC-SEM-LIT-0101 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:14:w64` | `isize`/`usize` 字面量范围 | w64 | **covered** | TC-TOOL-SEM-0016 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:15:w32` | `@padding`/结构体求和 | w32 | **covered** | TC-SEM-LAYOUT-0001 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:15:w64` | `@padding`/结构体求和 | w64 | **covered** | TC-SEM-LAYOUT-0002 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:16:w32` | @range` 的 `isize`/`usize` 参数；`@align` 的 `N | w32 | **covered** | TC-SEM-ANN-0001, TC-SEM-ANN-0002, TC-TOOL-SEM-0120 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:16:w64` | @range` 的 `isize`/`usize` 参数；`@align` 的 `N | w64 | **covered** | TC-TOOL-SEM-0017, TC-TOOL-SEM-0018, TC-TOOL-SEM-0121 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:17:w32` | read`/`write` 的 `isize`/`usize | w32 | **covered** | TC-TOOL-SEM-0011 | standard §14.2.2, test plan §3.6/§8.2 |
| `flip32_64:17:w64` | read`/`write` 的 `isize`/`usize | w64 | **covered** | TC-TOOL-SEM-0012 | standard §14.2.2, test plan §3.6/§8.2 |

### Annotation (`annotation`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `annotation:@unsafe:coverage` | @unsafe | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0231, TC-SEM-ANN-0204 | §2.6, §9.6; test plan §3.6 |
| `annotation:@safe:coverage` | @safe | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0230, TC-SEM-ANN-0204 | §2.6, §9.6; test plan §3.6 |
| `annotation:@fast:coverage` | @fast | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0204, TC-TOOL-SEM-0110 | §2.6, §9.6; test plan §3.6 |
| `annotation:@fast_math:coverage` | @fast_math | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0205 | §2.6, §9.6; test plan §3.6 |
| `annotation:@pure:coverage` | @pure | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0206, TC-TOOL-SEM-0110 | §2.6, §9.6; test plan §3.6 |
| `annotation:@readonly:coverage` | @readonly | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0224, TC-TOOL-SEM-0110 | §2.6, §9.6; test plan §3.6 |
| `annotation:@nounwind:coverage` | @nounwind | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0232, TC-TOOL-SEM-0110 | §2.6, §9.6; test plan §3.6 |
| `annotation:@willreturn:coverage` | @willreturn | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0226 | §2.6, §9.6; test plan §3.6 |
| `annotation:@no_overflow:coverage` | @no_overflow | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0227, TC-TOOL-SEM-0110 | §2.6, §9.6; test plan §3.6 |
| `annotation:@no_alias:coverage` | @no_alias | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0228, TC-TOOL-SEM-0110 | §2.6, §9.6; test plan §3.6 |
| `annotation:@nonnull:coverage` | @nonnull | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0208, TC-SEM-ANN-0209, TC-TOOL-SEM-0110 | §2.6, §9.6; test plan §3.6 |
| `annotation:@align:coverage` | @align | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0210, TC-SEM-ANN-0211, TC-SEM-ANN-0212, TC-SEM-ANN-0213, TC-SEM-ANN-0225, TC-TOOL-SEM-0110, TC-TOOL-SEM-0116, TC-TOOL-SEM-0120, TC-TOOL-SEM-0121, TC-SEM-ANN-0234, TC-SEM-ANN-0235, TC-SEM-ANN-0236, TC-SEM-ANN-0238, TC-SEM-ANN-0239, TC-SEM-ANN-0240, TC-SEM-ANN-0242, TC-SEM-ANN-0243, TC-SEM-ANN-0244, TC-SEM-ANN-0245, TC-SEM-ANN-0246, TC-SEM-ANN-0248, TC-TOOL-SEM-0124, TC-TOOL-SEM-0125, TC-TOOL-SEM-0127, TC-TOOL-SEM-0128, TC-TOOL-SEM-0130, TC-TOOL-SEM-0131, TC-TOOL-SEM-0132, TC-TOOL-SEM-0133, TC-SEM-ANN-0249, TC-SEM-ANN-0250, TC-TOOL-SEM-0134, TC-TOOL-SEM-0135, TC-TOOL-SEM-0137, TC-TOOL-SEM-0138, TC-TOOL-SEM-0139, TC-SEM-ANN-0252, TC-SEM-ANN-0254, TC-SEM-ANN-0255, TC-SEM-ANN-0256, TC-SEM-ANN-0257, TC-SEM-ANN-0258, TC-TOOL-SEM-0140, TC-TOOL-SEM-0141 | §2.6, §9.6; test plan §3.6 |
| `annotation:@align:const_path_value` | @align | const_path_value | **covered** | TC-SEM-ANN-0234, TC-SEM-ANN-0235, TC-SEM-ANN-0236, TC-SEM-ANN-0238, TC-SEM-ANN-0239, TC-SEM-ANN-0240, TC-SEM-ANN-0242, TC-SEM-ANN-0243, TC-SEM-ANN-0244, TC-SEM-ANN-0245, TC-SEM-ANN-0246, TC-SEM-ANN-0248, TC-TOOL-SEM-0116, TC-TOOL-SEM-0124, TC-TOOL-SEM-0125, TC-TOOL-SEM-0126, TC-TOOL-SEM-0127, TC-TOOL-SEM-0128, TC-TOOL-SEM-0129, TC-TOOL-SEM-0130, TC-TOOL-SEM-0131, TC-TOOL-SEM-0132, TC-TOOL-SEM-0133, TC-UNIT-ANN-0001, TC-SEM-ANN-0249, TC-SEM-ANN-0250, TC-TOOL-SEM-0134, TC-TOOL-SEM-0135, TC-TOOL-SEM-0137, TC-TOOL-SEM-0138, TC-TOOL-SEM-0139, TC-SEM-ANN-0252, TC-SEM-ANN-0253, TC-SEM-ANN-0254, TC-SEM-ANN-0255, TC-SEM-ANN-0256, TC-SEM-ANN-0257, TC-SEM-ANN-0258, TC-TOOL-SEM-0140, TC-TOOL-SEM-0141 | §9.6 constant-path endpoint value: power-of-two/lo<=hi/W |
| `annotation:@range:coverage` | @range | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0215, TC-SEM-ANN-0214, TC-SEM-ANN-0216, TC-SEM-ANN-0217, TC-SEM-ANN-0218, TC-SEM-ANN-0219, TC-SEM-ANN-0220, TC-SEM-ANN-0221, TC-TOOL-SEM-0110, TC-TOOL-SEM-0116, TC-SEM-ANN-0233, TC-SEM-ANN-0237, TC-SEM-ANN-0241, TC-SEM-ANN-0247, TC-SEM-ANN-0248, TC-TOOL-SEM-0124, TC-TOOL-SEM-0125, TC-TOOL-SEM-0127, TC-TOOL-SEM-0128, TC-TOOL-SEM-0133 | §2.6, §9.6; test plan §3.6 |
| `annotation:@range:const_path_value` | @range | const_path_value | **covered** | TC-SEM-ANN-0237, TC-SEM-ANN-0241, TC-SEM-ANN-0247, TC-SEM-ANN-0248, TC-TOOL-SEM-0116, TC-TOOL-SEM-0124, TC-TOOL-SEM-0125, TC-TOOL-SEM-0127, TC-TOOL-SEM-0128, TC-TOOL-SEM-0133, TC-UNIT-ANN-0001 | §9.6 constant-path endpoint value: power-of-two/lo<=hi/W |
| `annotation:@padding:coverage` | @padding | coverage | **covered** | TC-TOOL-SEM-0019, TC-SEM-ANN-0229, TC-SEM-CONST-0001, TC-SEM-CONST-0002, TC-SEM-CONST-0003 | §2.3, §2.6; test plan §3.6 |
| `annotation:@inline:coverage` | @inline | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0207 | §2.6, §9.6; test plan §3.6 |
| `annotation:@noinline:coverage` | @noinline | coverage | **covered** | TC-TOOL-SEM-0109, TC-SEM-ANN-0207 | §2.6, §9.6; test plan §3.6 |

### Device policy (`device_policy`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `device_policy:TC_DEV_REJECT:trap_mapping` | TC_DEV_REJECT | trap_mapping | **covered** | TC-RT-DEV-0001 | design §8 (TcDevicePolicy), test plan §3.6/§7.5 |
| `device_policy:TC_DEV_READ:trap_mapping` | TC_DEV_READ | trap_mapping | **covered** | TC-UNIT-VM-0006 | design §8 (TcDevicePolicy), test plan §3.6/§7.5 |
| `device_policy:TC_DEV_READWRITE:trap_mapping` | TC_DEV_READWRITE | trap_mapping | **covered** | TC-UNIT-VM-0006 | design §8 (TcDevicePolicy), test plan §3.6/§7.5 |
| `device_policy:TC_DEV_VOLATILE:trap_mapping` | TC_DEV_VOLATILE | trap_mapping | **covered** | TC-UNIT-VM-0006 | design §8 (TcDevicePolicy), test plan §3.6/§7.5 |

### I/O source state (`io_source_state`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `io_source_state:TC_IO_OK:path` | TC_IO_OK | path | **covered** | TC-RT-IO-0002 | design §7.2 (TcIoSrc), test plan §3.6/§7.5 |
| `io_source_state:TC_IO_EOF:path` | TC_IO_EOF | path | **covered** | TC-RT-IO-0004 | design §7.2 (TcIoSrc), test plan §3.6/§7.5 |
| `io_source_state:TC_IO_ERROR:path` | TC_IO_ERROR | path | **covered** | TC-UNIT-VM-0006 | design §7.2 (TcIoSrc), test plan §3.6/§7.5 |
| `io_source_state:SHORT_READ:path` | TC_IO_OK (short read) | path | **covered** | TC-UNIT-VM-0006 | design §7.2 (TcIoSrc), test plan §3.6/§7.5 |

### Exit strategy (`exit_strategy`)

| Row ID | Item | Slot | Status | Case IDs | Spec |
|---|---|---|---|---|---|
| `exit_strategy:normal_exit:branch` | normal_exit | branch | **covered** | TC-RT-INT-0001 | design §8 (TcExitPolicy), standard §13.1, test plan §3.6 |
| `exit_strategy:trap_exit:branch` | trap_exit | branch | **covered** | TC-RT-CTRL-0002 | design §8 (TcExitPolicy), standard §13.1, test plan §3.6 |
