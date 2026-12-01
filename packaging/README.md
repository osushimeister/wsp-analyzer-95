# Windows配布版のビルド

64ビット版WindowsとPython 3.11以降（Tcl/Tkを含む）を使用します。ソースのルートで実行してください。

```powershell
python -m pip install -r requirements.txt
python -m pip install --target .build_tools/python pyinstaller==6.22.3
```

[NSIS公式配布](https://sourceforge.net/projects/nsis/files/NSIS%203/3.13/) の `nsis-3.13.zip` を展開し、`.build_tools/nsis-3.13/Bin/makensis.exe` を配置します。

使用したZIPのSHA-256:

```text
ba63dffc4410ee89193e1cb5a41989991bd77c61068da17e3156d136b7b0b3d8
```

```powershell
python packaging/build_windows.py
```

既定ではPC内の一時フォルダでビルドし、`release/` にアプリ本体・セットアップ・ライセンス・説明ファイルを生成します。共有フォルダでのビルドは時間がかかるため、作業場所はローカルを推奨します。`--work-dir` と `--release-dir` で変更できます。

フォルダ版・単一EXE版・インストール後のアプリで、既知の被覆率、欠測、総量、両方のヒートマップ表示、配色、数式・日本語・斜体、各形式への保存を検証します。更新・修復・ダウングレード防止・ユーザーファイル保持も検証します。インストーラの検証は一時フォルダの専用モードで行い、通常のインストール先、レジストリ、ショートカットを変更しません。

旧版インストーラがある場合は `--previous-installer PATH` で実際の旧版から検証できます。ない場合は、検証用フォルダに模擬の旧版状態を作って更新処理を検証します。検証レポートにはどちらを使ったかを区別して記録します。

配布時はアプリ・インストーラに加え、GPL本文・著作権表示・第三者ライセンス通知を同梱し、同じバージョンの対応するソースとビルド手順を取得できるようにしてください。コード署名は別途、配布者の証明書で行います。

`release/`、`.build_tools/`、`.build_work/`、EXE・ZIP・ログはGitへ追加しません。ローカルの検証レポートには一時フォルダのパスが含まれるため、そのまま公開せず必要な項目を確認してください。
