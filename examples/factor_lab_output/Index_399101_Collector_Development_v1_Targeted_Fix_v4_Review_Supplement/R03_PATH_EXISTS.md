# R03 inspect / calendar_reader 的 Path.exists

本包只读。不为消除 Path.exists 改代码。

## calendar_reader.py

- 18 行：`self.calendar_path.exists()`
- 20 行：`self.calendar_path.read_text(...)`
- 默认路径来自 constants.py 20 行的固定 Qlib 日历。V4 Fixture 测试通过 make_env 传入临时 calendar.txt。
- `Path.exists()` 与 `read_text()` 都会跟随符号链接。
- 该读取不写 capture，不写 Registry，不写 Forward。
- 若日历文件被换成符号链接，会读到目标内容。这是只读信任边界限制，不是 capture 写入旁路。
- 判定：设计限制。需要记录。当前证据不足以把它升级为已证实的保护区写入漏洞。

## isolation_guard.inspect / Path.exists

- `_root_deny_reason` 107 行：`requested_path.exists()` 且 `is_symlink()`，并且 realpath 落入保护区时，记 `SYMLINK_ESCAPE`。
- `_realpath_for_check` 123 行：向上寻找已存在父路径时使用 `current.exists()`。`exists()` 跟随符号链接。
- `inspect` 131-140 把该 realpath 交给后续 `check_write`。
- `check_write` 167-174：realpath 必须位于 capture 根内，且不得落入保护区。
- 因此 inspect 的 Path.exists 会影响允许写入/拒绝的判定，不是纯日志读取。
- 业务枚举已改走 Guard；inspect 仍用 Path API 做路径解析。

## 边界结论

1. calendar_reader：固定只读路径，跟随符号链接，属于设计限制。
2. inspect：Path.exists 参与 capture 写路径判定。它不是 audit_exporter 那种枚举旁路，但仍是路径解析对符号链接的跟随点。
3. 本包未构造 inspect 符号链接用例，不能声称该点已被测试证明安全或已被证明可利用。

本项：PASS_WITH_LIMITATIONS。
