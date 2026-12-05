# restic-profile

[English](https://github.com/ak1ra-lab/restic-profile/blob/master/README.md) | **简体中文**

[![CI](https://img.shields.io/github/actions/workflow/status/ak1ra-lab/restic-profile/.github%2Fworkflows%2Fci.yml?branch=master)](https://github.com/ak1ra-lab/restic-profile/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/actions/workflow/status/ak1ra-lab/restic-profile/.github%2Fworkflows%2Frelease.yml?label=release)](https://github.com/ak1ra-lab/restic-profile/actions/workflows/release.yml)
[![PyPI - Version](https://img.shields.io/pypi/v/restic-profile-cli)](https://pypi.org/project/restic-profile-cli/)
[![Ansible Galaxy](https://img.shields.io/badge/galaxy-ak1ra__lab.restic__profile-1f6feb)](https://galaxy.ansible.com/ui/repo/published/ak1ra_lab/restic_profile/)
[![Docs](https://img.shields.io/badge/docs-online-0a7ea4)](https://ak1ra-lab.github.io/restic-profile/)

基于配置文件的 [restic](https://restic.net/) 自动化工具，通过 Ansible 部署。

本仓库是一个 Ansible 集合（`ak1ra_lab.restic_profile`），以及它安装的
`restic-profile` CLI：

- **restic-profile** - 读取 YAML、TOML 或 JSON 配置，运行 `restic backup` /
  `forget` / `prune`，支持钩子与基于 Apprise 的多平台通知。
- **restic_profile** 角色 - 部署 CLI、渲染 `restic-profile.yaml`，并为每个
  profile 管理一个 systemd 定时器（含用户级 `systemd_scope: user`）。
- **restic_rest_server** 角色 - 部署 [rest-server](https://github.com/restic/rest-server)
  实例，提供远程备份存储。

## 安装 Ansible 集合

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

```shell
ansible-galaxy collection install -r requirements.yml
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

从 [Ansible 示例][examples] 中选择一个示例，填写 `host_vars` 后运行 playbook。
控制节点搭建参见 [Ansible 工具链][toolchain]；若从源码构建 restic
（`restic_profile_restic_install_source: go_build`），还需要 `go` 工具链。

## 安装 CLI

CLI 可独立使用，不需要 Ansible、root 或 systemd；但需要安装 `restic` 并确保它在
`PATH` 中：

```shell
uv tool install restic-profile-cli
restic-profile --help
```

从 [配置模板][config] 开始。

## 文档

完整文档：<https://ak1ra-lab.github.io/restic-profile/zh/>

- [Ansible 示例][examples]
- [配置模板][config]
- [CLI 参考][cli]
- [restic-rest-server][server]
- [Ansible 工具链][toolchain]

## 开发

```shell
uv sync --group dev
just fmt
just lint
just typecheck
just test
```

`just collections-install` 会从 Galaxy 安装已发布版本，用于消费者视角的检查。
`just ansible-lint` 与 `just molecule-*` 会先运行
`just collections-install-local`，因此使用当前工作树，并在隔壁
`../ansible-collection-general` checkout 存在时使用它。

Ansible、Molecule、发布与文档工作流见
[AGENTS.md](https://github.com/ak1ra-lab/restic-profile/blob/master/AGENTS.md)。

[examples]: https://ak1ra-lab.github.io/restic-profile/zh/restic-profile/examples/
[config]: https://ak1ra-lab.github.io/restic-profile/zh/restic-profile/config/
[cli]: https://ak1ra-lab.github.io/restic-profile/zh/restic-profile/cli/
[server]: https://ak1ra-lab.github.io/restic-profile/zh/restic-rest-server/
[toolchain]: https://ak1ra-lab.github.io/restic-profile/zh/ansible-toolchain/
