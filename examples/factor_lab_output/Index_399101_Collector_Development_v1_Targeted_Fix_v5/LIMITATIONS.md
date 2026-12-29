# 限制

- FIX-01 隔离结论为 NOT_PROVEN。同 UID 下无法阻止已打开目录被 rename；dirfd 跟随 inode。
- V5-01-05：写入过程中移动后，检测到之前已有 32 字节写入；随后清理本次新建文件。不能把清理成功等同于窗口内零写入。
- 重复 F_GETPATH / lstat / inode 检查不能消除 TOCTOU。
- PROCESS_LEVEL_RECOVERY：NOT_VERIFIED
- Clock reliability：NOT_VERIFIED
- 真实 Fetcher 未实现；ALLOW_REAL_NETWORK=False
- calendar_reader 仍 Path.exists 只读 Qlib 日历
- inspect 仍 Path.exists
- checksum 仍不是前序哈希链
- FIX-02 本轮未改
- 本包不授权 Phase 4、Paper、Live、真实采集
