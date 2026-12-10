# CodemagicのiOSビルド番号を自動採番する

同じ`pubspec.yaml`のビルド番号で再ビルドすると、既に受理された番号の再利用になる。
利用者のログでは最大番号が32、続いて33と報告され、番号33での再実行/複数回実行も確認された。
再実行のたびにソースをコミットし直す運用を避けるため、Codemagicのプロジェクト共通カウンターを使う。

## 管理画面で行う設定（初回のみ）

リポジトリに`codemagic.yaml`はなく、現在の署名/アップロード設定は管理画面側で管理されている。
既存設定を失わないよう、新しいYAMLワークフローは追加していない。

1. Codemagicで対象アプリと、使用中のiOSワークフローの設定を開く。
2. Buildの直前の「＋」から **Pre-build script** を開く。
3. 既存スクリプトを残したまま、最後に次を追加する。

```sh
#!/bin/sh
set -e
python3 "$CM_BUILD_DIR/tools/ci/set_ios_build_number.py"
```

4. FlutterのBuild argumentsに固定の`--build-number`があれば外す。
   Environment variablesに固定の`FLUTTER_BUILD_NUMBER`があれば外す。
   `--build-name`/`FLUTTER_BUILD_NAME`を指定する場合は、今回は`1.0.9`に合わせる。
5. 既存の採番スクリプトがある場合、同じ番号を後から上書きしないよう一本化する。
   署名・公開・認証キーの設定は変更しない。
6. 保存後、`feat/news-only-compact`の最新コミットから新しいビルドを**1件**開始する。
   同じ古いIPAの再アップロードではなく、新しいビルドを作る。
7. Pre-buildログに`Prepared iOS version 1.0.9, build ...`が表示されることを確認する。
   IPAのビルド番号もその値になっていることを確認する。

すべてのiOSアップロードワークフローを同じプロジェクトの同じ採番方式に揃える。
別プロジェクト、手元のXcode、古いワークフローの番号とは自動同期しない。
複数のアップロードが並行すると先に大きい番号が受理されることもあるため、
今回の再実行は1件ずつ行う。既存のビルド状況をエージェントが確認したわけではない。

## 番号の決め方

`1000 + PROJECT_BUILD_NUMBER`。例：共通カウンターが35ならビルド番号は1035。
番号は連番を飛ばしてよく、確認済みのアップロード番号33を超える。
`BUILD_NUMBER`はワークフロー別なので、この用途では使わない。
公開用の版名`1.0.9`は維持し、CIの作業コピーのビルド番号だけ変更する。

スクリプトはAPI・ネットワーク・認証情報を使わない。Gitへの書き込み、push、
App Store Connect操作、IPAアップロードはしない。ログには版名と計算した番号だけを出す。
欠損/不正な共通カウンター、番号の降下、競合するFlutter環境変数では失敗して止める。
オフセットの変更や他の採番元との併用では、App Store Connect上の最新番号を再確認する。
このスクリプト単体ではビルド引数の上書きや他環境の番号競合を検出できない。

一度1000番台をアップロードした後は、ローカル用の`+34`をそのまま再アップロードしない。
同じCI採番を使うか、受理済み最大値を超える番号で新しくビルドする。

## 検証

```powershell
.\tools\admin_analytics\.venv\Scripts\python.exe -m unittest discover -s tools/ci -p "test_*.py" -v
```

共通カウンターの増分、CRLFと依存記述の維持、欠損/不正値、競合変数、dry-run、
同一ジョブでの再適用、番号を下げないことをテストする。実API認証は不要。

[Codemagic公式：共通カウンターとFlutterの採番](https://docs.codemagic.io/knowledge-codemagic/build-versioning/)、
[Workflow Editorのスクリプト追加](https://docs.codemagic.io/flutter-configuration/custom-scripts/)
