# 第三者コンポーネント

本プロジェクト自身はGPL-3.0-onlyです。依存ライブラリやビルドツールをGPLへ変更するものではありません。

| コンポーネント | 主な用途 | ライセンスの参照先 |
|---|---|---|
| Python / Tcl / Tk | 実行環境・GUI | PSF / Tcl・Tkの各ライセンス |
| NumPy / SciPy | 数値処理・画像補正・空間処理 | 各プロジェクトのBSD系ライセンスと同梱通知 |
| Pillow | 画像の読み書き | PillowのMIT-CMUライセンスと同梱通知 |
| Matplotlib | 図・数式・書き出し | MatplotlibのPSFベースのライセンスと同梱通知 |
| PyInstaller | Windows EXEの生成 | GPLとブートローダー配布例外 |
| NSIS | Windowsインストーラ | [NSIS.txt](NSIS.txt)（圧縮モジュール等の条件を含む） |

上記は案内です。適用される正確な条件・著作権表示は各コンポーネントの原文を参照してください。

[THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt) は開発時のWindows配布版に含まれたライブラリの通知です。依存バージョンや配布方法を変える場合は、ビルド時に導入されるコンポーネントのライセンスを確認し、配布物にも必要な表示を同梱してください。

このソースリポジトリにはNumPy等のライブラリ本体、Python本体、PyInstallerやNSISの実行ファイル、Microsoftのフォントは同梱していません。デモの感水紙画像とアイコン生成コードは本プロジェクトで作成したものです。
