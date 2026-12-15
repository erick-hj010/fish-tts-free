# 测试

纯标准库离线测试（Python 3.11+），网络全程 mock，不用真 key：

```bash
python3 -B -m unittest discover -s tests -v
```

覆盖 key 读取与权限、响应类型/截断校验、重试策略、分段上限与
标签配对、批量防混批、重定向剥离授权头、probe 互斥、voice 链接
提取与 CLI 主流程。真实 Fish Audio 服务行为不在覆盖内。
