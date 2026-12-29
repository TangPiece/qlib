# R01 根目录移动后的 TOCTOU

本包只读。未改代码，未重跑测试，未做新的注入复现。

## 已验证事实

1. 写/追加/读/枚举/replace/unlink 入口会先调用 `_assert_root_still_safe`。
   - isolation_guard.py 217-245：fstat 核验根 fd inode；lstat 当前路径；再 F_GETPATH；落入保护区则 `ROOT_MOVED_TO_PROTECTED`。
2. 打开前再次复核：
   - write_new_bytes 452、459
   - append_bytes 497、503
   - read_bytes 528、534
   - listdir_nofollow 327
   - write_state_bytes 582、595
   - unlink_tmp 623、631
3. 相对打开后还有一次 fd 路径核验：
   - `_ensure_parent_dirfd` 420：`_assert_dirfd_matches_root`，比较 F_GETPATH 与 `self.capture_root`
   - 文件打开后 `_assert_under_root_fd` 368-375：F_GETPATH 落入保护区或不在 capture 根下则 `TOCTOU_PATH_CHANGED`
4. 因此，“检查通过后立刻移动到保护区，后续操作必然成功”这一点，现有代码并非完全没有后置检查。后置检查依赖 macOS F_GETPATH=50。

## 三种根目录变化，按现有代码与历史测试分别说明

### 根目录被移动到保护区
- 若移动发生在下一次操作开始前：V3-01-02 历史测试覆盖 write/append/read/replace/unlink，期望 `ROOT_MOVED_TO_PROTECTED`。V4 未重跑该测试。
- 若移动发生在 `_assert_root_still_safe` 通过之后、`_ensure_parent_dirfd` 之前：下一次 `_assert_dirfd_matches_root` 可能因 F_GETPATH 与旧 `capture_root` 不一致而拒绝。本包未实测。
- 若移动发生在 `_assert_under_root_fd` 通过之后、写入完成之前：已打开 fd 仍指向同一 inode。此时文件可能已经在保护区路径上被创建或继续写入。随后若再核验，可能拒绝，但写入窗口已经存在。本包未实测。

### 根目录被替换
- V4-01-02：先把原 capture 改名为 capture_old，再在原路径新建目录。write/append/read/listdir/replace/unlink 均返回 `ROOT_PATH_FD_MISMATCH`；替换目录只剩 marker.txt；原 keep.txt 仍在。
- 该测试是操作前替换，不是检查与打开之间的替换。

### 根目录变成符号链接
- `_assert_root_still_safe` 227-238：当前路径若为符号链接，返回 `ROOT_PATH_FD_MISMATCH`。
- V4 没有单独把 capture 根替换成符号链接的测试。V4-01-01 测的是 audit 文件符号链接到 Registry，实际拒绝原因是 `PROTECTED_PATH`。

## 未验证事项

- 没有现场复现“检查通过后移动到保护区，写/追加/replace/unlink 是否仍成功”。
- 不能仅凭 inode 检查通过得出隔离边界已成立。
- 创建文件发生在 `_assert_under_root_fd` 之前：write_new_bytes 466 先 `os.open(O_CREAT|O_EXCL)`，477 才核验文件 fd。若此时根已进入保护区，空文件可能先出现在保护区，再尝试按同一 inode 清理。本包未实测残留。

## 结论

现有证据不能证明：根目录在检查通过后移入保护区时，已打开 dirfd 一定不能再写入。  
FIX-01 隔离边界仍未成立。  
本项：REVISE。
