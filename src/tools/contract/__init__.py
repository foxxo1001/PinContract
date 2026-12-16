"""``pin_contract.yaml`` 基线引擎（Layer 3）。

包含三块确定性能力：

- :mod:`src.tools.contract.hashing` —— ``docs/INTERFACES.md`` §3.2 双轨 SHA-256；
- :mod:`src.tools.contract.paths` —— contract_dir 解析基准与受保护制品路径集合；
- :mod:`src.tools.contract.init` —— ``pincontract init`` 基线生成、落盘/覆盖与退出码。

本包只读写 ``pin_contract.yaml`` 与独立快照目录，绝不修改 ``.eprj3`` 与固件文件。
"""
