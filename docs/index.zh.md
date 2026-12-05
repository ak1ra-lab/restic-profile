# restic-profile

基于配置文件的 [restic](https://restic.net/) 自动化工具，通过 Ansible 部署。

本项目是一个 Ansible 集合（`ak1ra_lab.restic_profile`），用于在本地或远程主机上
安装并配置 `restic-profile` CLI：

- **restic-profile** CLI - 读取 YAML、TOML 或 JSON 配置文件，运行 `restic backup` /
  `forget` / `prune`，支持钩子与基于 Apprise 的多平台通知。
- **restic_profile** 角色 - 部署 CLI、渲染 `restic-profile.yaml`，并为每个
  profile 管理一个 systemd 定时器（含用户级 `systemd_scope: user`）。
- **restic_rest_server** 角色 - 部署 [rest-server](https://github.com/restic/rest-server)
  实例，提供远程备份存储。

## 使用 Ansible 部署

从 Ansible Galaxy 安装已发布的集合：

```shell
ansible-galaxy collection install ak1ra_lab.restic_profile
```

或在调用方的 `requirements.yml` 中固定版本：

```yaml
---
collections:
  - name: ak1ra_lab.restic_profile
    version: ">=0.7.0"
```

Galaxy 会自动解析 `ak1ra_lab.general` 和 `community.general` 依赖。集合要求
`ansible-core >= 2.19`。仓库还提供 `meta/execution-environment.yml` 以及
`ansible-builder` 使用的控制端 `requirements.yml`。

两个 playbook 仍保留在本仓库，并包含在 Galaxy 产物中。需要配合示例 inventory
目录运行时，克隆仓库：

```shell
git clone https://github.com/ak1ra-lab/restic-profile.git
cd restic-profile
ansible-galaxy collection install --force --collections-path .ansible/collections .
ansible-playbook playbooks/restic-profile.yaml
```

安装当前 checkout 时会同时解析 `galaxy.yml` 中声明的 `ak1ra_lab.general` 与
`community.general` 依赖。

然后从 [restic-profile 示例](restic-profile/examples.md) 中选择一个示例并填写你的
host_vars。控制节点搭建参见 [Ansible 工具链](ansible-toolchain.md)。若从源码构建
restic（`restic_profile_restic_install_source: go_build`），控制节点还需要 `go`
工具链。

## 独立 CLI（无需 Ansible）

该 CLI 也发布到 PyPI，可用于手动或 cron 驱动的场景 - 无需 Ansible、root 或 systemd：

```shell
uv tool install restic-profile-cli
restic-profile -c /path/to/my.yaml --check
restic-profile -c /path/to/my.yaml myprofile
```

可以从 [配置模板](restic-profile/config.md) 开始（YAML、TOML、JSON 共用同一套数据结构）。

## 页面

| 你想...                                         | 从这里开始                                  |
| ----------------------------------------------- | ------------------------------------------- |
| 使用 Ansible 部署备份配置文件                   | [Ansible 示例](restic-profile/examples.md)  |
| 搭建 Ansible 工具链                             | [Ansible 工具链](ansible-toolchain.md)      |
| 编写用于非 Ansible 场景的 YAML / TOML / JSON 配置 | [配置模板](restic-profile/config.md)   |
| 了解 CLI 参数                                   | [CLI 参考](restic-profile/cli.md)           |
| 部署备份服务器 (rest-server)                    | [restic-rest-server](restic-rest-server.md) |

参见 `roles/restic_profile/defaults/main.yaml` 了解所有角色变量及其默认值。
