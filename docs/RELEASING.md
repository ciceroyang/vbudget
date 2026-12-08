# 怎么发版

这个包用 **PyPI Trusted Publishing**：不保存 token，改由 GitHub Actions 用 OIDC 换一次性上传凭据。
所以发一个版本 = 打 tag + 建一个 GitHub Release，剩下的事 CI 做。

## 一次性配置（只做一次）

1. 打开 <https://pypi.org/manage/account/publishing/> → **Add a new pending publisher**
2. 按下表填（名字必须一字不差，否则 CI 拿不到授权）：

   | 字段 | 值 |
   |---|---|
   | PyPI Project Name | `vbudget` |
   | Owner | `ciceroyang` |
   | Repository name | `vbudget` |
   | Workflow name | `publish.yml` |
   | Environment name | `pypi` |

3. 在 GitHub 仓库 → Settings → Environments 里建一个叫 `pypi` 的 environment（可以不设保护规则）。

配完之后 `vbudget` 这个名字才会被认领；第一次发布成功前，它在 PyPI 上仍然不存在。

## 每次发版

```powershell
# 1. 改版本：pyproject.toml 的 version，同时给 CHANGELOG.md 开一节
# 2. 本地构建并自验（会把 wheel 解开、从里面 import 一遍）
.venv\Scripts\python.exe scripts\build_release.py --verify

# 3. 提交 + 打 tag
git add -A
git commit -m "release: 0.3.1"
git tag -a v0.3.1 -m "vbudget 0.3.1"
git push origin main --tags
```

4. GitHub → Releases → **Draft a new release** → 选刚打的 tag → 把 `RELEASE_NOTES.md` 的内容贴进正文 → **Publish release**
5. `publish` 工作流随之运行：先构建、装进干净 venv 跑一次 `vbudget --version`，再上传 PyPI。看 Actions 页面确认两个 job 都是绿的。
6. 回读验证：

   ```powershell
   pip index versions vbudget
   python -m venv /tmp/x && /tmp/x/bin/pip install vbudget==0.3.1 && /tmp/x/bin/vbudget demo --help
   ```

## 上不去的时候查什么

| 现象 | 原因 |
|---|---|
| `publish` job 报 `Trusted publishing exchange failure` | 上面那张表的五格有一格不对；PyPI 的 pending publisher 和仓库现在的位置必须完全一致 |
| `File already exists` | 版本号没变。PyPI 不允许覆盖同一个版本，改版本号重发 |
| `Invalid value for requires-python` / metadata 报错 | `pyproject.toml` 的字段不合法，本地跑一次 `scripts/build_release.py` 会先暴露（它自己写 METADATA） |

## 发了之后不能撤回

PyPI 不允许删除某个版本的产物，只能 **yank**（`https://pypi.org/manage/project/vbudget/release/<版本>/` → Yank）。
yank 之后 `pip install vbudget` 不会选它，但它仍然可下载、可被钉住。所以发之前务必先在干净的 venv 里装一遍。

## 第一次发布：现在就能做

`v0.3.0` 这个 tag 已经在了，但那个 GitHub Release 建于 `publish.yml` 之前，所以不会自动触发。两种走法：

- **手动跑一次**：配好上面的 pending publisher 后，GitHub → Actions → publish → **Run workflow**（`workflow_dispatch` 已开）。它会构建、在干净 venv 里装一遍、再上传 PyPI。
- **或者发 0.3.1**：把 `pyproject.toml` 的 version 改成 `0.3.1`、CHANGELOG 加一节、打 tag、建 Release，走正常流程。

第一次成功后，PyPI 上的 `vbudget` 才是你的；之后才能用 `pip install vbudget`。

## README 改了之后

PyPI 页面用的是 `PYPI.md`，它是从 `README.md` 生成的（图片和文档链接换成绝对地址，否则在 PyPI 上是死链）：

```powershell
.venv\Scripts\python.exe scripts\build_pypi_readme.py
```

`PYPI.md` 是**入库的生成物**——`pyproject.toml` 的 `readme` 指向它，所以 `pip install git+https://...` 与 CI 的 `python -m build` 都靠它。改了 README 忘了重跑，PyPI 页面就停在旧内容上。
