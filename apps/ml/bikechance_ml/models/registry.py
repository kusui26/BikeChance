"""どの版を配るかを引き、成果物を読む（W4 プラン §6.5、開発プラン §8.4）。

**「いま何を配っているか」の正は DB**（`model_versions`）である。W3 の段 8 では
環境変数（`BASELINE_MODEL_VERSION`）で指定していたが、配るものが 2 つ以上になった
時点で登録簿に移した（W4-08）。

**種類で分岐するのはここだけ。** `jobs/infer.py` は `Predictor` を 1 つ受け取るだけで、
ベースラインか LightGBM かを知らない。

**配信側は `lightgbm` を読み込まない**（PR E′）。LightGBM の成果物は木の構造そのものを
持ち、`models/forest.py` が numpy で歩く。当てはめる側（`jobs/fit_lightgbm.py`）だけが
`lightgbm` に依存する（§12 の 126）。

**成果物を置く口もここに 1 つだけ置く**（`upload_artifact`）。配信中（active・shadow）の
版と同じ名前なら置かない（W6-19、契約 38）——登録簿を知っているのがここだからである。

**読んだ成果物は版ごとに持つ**（W6-02、契約 31）。active と shadow を同じ周期に使うので、
1 つだけ持つと互いを追い出し、毎周期落とし直す（W6 プランの所見 189）。**持つのは、その
周期に使う版だけ**（`retain`）で、上限は `CACHE_LIMIT`。

**合成器**（`composite`。W6 の PR H、D-33）は B3・森・門の表を 1 つに持つ。**プロファイルを
読めなかった周期は全セル B3 の形に替える**（`for_cycle`。契約 33）——種類で形を替えるのも
ここだけである。
"""

import threading
from collections.abc import Collection
from dataclasses import dataclass
from typing import Final, Protocol

import pyarrow as pa

from bikechance_ml.baselines.artifact import from_bytes as baseline_from_bytes
from bikechance_ml.features import feature_sets
from bikechance_ml.features.schema import PROFILE_COLUMNS
from bikechance_ml.models import artifact as lightgbm
from bikechance_ml.models import composite
from bikechance_ml.models.predictor import BaselinePredictor, Predictor

#: 成果物の置き場所（0027 のバケット）。**`gbfs-parquet` には相乗りさせない**：
#: あちらは Parquet の MIME しか許さず、寿命も作り直し方も違う（W3 プラン §12 の 106）。
MODEL_BUCKET: Final[str] = "models"

#: `model_versions.kind` の値。
BASELINE_KIND: Final[str] = "baseline"
LIGHTGBM_KIND: Final[str] = "lightgbm"
COMPOSITE_KIND: Final[str] = composite.KIND

#: **推論が作れる特徴量の版でなければ配らない**種類（森がすべての列を読む）。
STRICT_FEATURE_KINDS: Final[frozenset[str]] = frozenset({LIGHTGBM_KIND, COMPOSITE_KIND})

#: 配信中の状態。**この名前では成果物を置かない**（W6-19、契約 38）。
#: `register_model_version`（0038）が行を登録し直させないのと同じ 2 つである。
SERVING_STATUSES: Final[frozenset[str]] = frozenset({"active", "shadow"})

#: `--upload` のヘルプ。**置く口（`upload_artifact`）の決まりをそのまま書く**
#: （`fit_baseline` と `fit_lightgbm` で同じ文）。
UPLOAD_HELP: Final[str] = (
    "Storage に置く（同じ名前が active・shadow なら置かずに止まる。"
    "candidate・retired は上書きする）"
)


def local_path(path: str) -> str:
    """`--local` の写しの中の、`models` の成果物のパス。**バケットの名前を頭に付ける**
    （`gbfs-parquet` はパスのまま。`analysis/mirror.py` が同じ並びで写す）。"""
    return f"{MODEL_BUCKET}/{path}"


def local_artifact(model_version: str) -> str:
    """写しの中の、森の成果物のパス（`models/lightgbm/<版>.json.gz`）。"""
    return local_path(lightgbm.artifact_path(model_version))


@dataclass(frozen=True)
class Registered:
    """`model_versions` の 1 行のうち、配るのに要る分だけ。"""

    model_version: str
    kind: str
    feature_set: str
    artifact_path: str
    status: str


class NoActiveModelError(RuntimeError):
    """配る版が登録されていない。**環境変数に落とさない**（正を 2 つ作らない）。"""


class UnknownModelError(RuntimeError):
    """指定された版が登録簿に無い。"""


class MissingArtifactError(RuntimeError):
    """成果物が Storage に無い。**代わりの値をでっち上げない。**"""


class FeatureSetMismatchError(RuntimeError):
    """成果物の特徴量の版が、いま作っている版と違う。**配らない。**"""


class ServingVersionError(RuntimeError):
    """配信中（active・shadow）の版と同じ名前で、成果物を置こうとした。**置かない。**"""


class ReadsModels(Protocol):
    """登録簿と成果物を読む口だけ。"""

    def active_model(self) -> Registered | None: ...
    def find_model(self, model_version: str) -> Registered | None: ...
    def download(self, bucket: str, path: str) -> bytes | None: ...


class FindsModels(Protocol):
    """登録簿を名前で引く口だけ（上書きを防ぐのに要る）。"""

    def find_model(self, model_version: str) -> Registered | None: ...


class PutsModels(FindsModels, Protocol):
    """成果物を置く口。**置く直前に登録簿を引く**ので、引く口も持つ。"""

    def upload(self, bucket: str, path: str, body: bytes, content_type: str) -> None: ...


#: 同時に持つ版の上限（W6-02）。**その周期に使う版**（active・shadow）に、手で試す候補が
#: 入っても足りる。超えたら、いちばん長く使っていない版から捨てる。
CACHE_LIMIT: Final[int] = 4

#: 読み込んだ版（`model_version` → 口）。**持っている版は取り直さない**（成果物は 2〜3 MB あり、
#: 5 分毎に取り直すと 1 日 900 MB の転送になる。開発プラン §8.2）。**並びは使った順**（最後が
#: いちばん新しい）。冷えれば消えるだけで正しさに影響しない。
_CACHE: dict[str, Predictor] = {}

#: `_CACHE` の出し入れを守る。**2 系統の周期が同じプロセスで並行に走りうる**（`/ml/infer` は
#: 同期の口で、FastAPI はスレッドで捌く）。**取りに行く間は握らない**（下りは秒単位になりうる）。
_CACHE_LOCK: Final = threading.Lock()


def forget() -> None:
    """キャッシュを捨てる。**テストが版をまたぐときに使う。**"""
    with _CACHE_LOCK:
        _CACHE.clear()


def active(source: ReadsModels) -> Registered:
    """いま配る版。**登録が無ければ止める。**"""
    found = source.active_model()
    if found is None:
        raise NoActiveModelError("active な版が model_versions に登録されていません")
    return found


def named(source: ReadsModels, model_version: str) -> Registered:
    """版を名指しで引く（候補を手で試すとき）。"""
    found = source.find_model(model_version)
    if found is None:
        raise UnknownModelError(f"登録されていない版です: {model_version}")
    return found


def refuse_serving(source: FindsModels, model_version: str) -> None:
    """**その名前が配信中（active・shadow）なら止める**（W6-19、契約 38）。

    版の名前は学習の最終日で決まるので、期間を変えて回し直すと同じ名前になる。
    置き直すと `model_versions` の行はそのままで**配る値だけが変わる**——昇格を経ずに
    （W5 プランの所見 157）。candidate・retired と、登録の無い名前は置ける。
    `register_model_version` が行を登録し直させる範囲と同じである。
    """
    found = source.find_model(model_version)
    if found is not None and found.status in SERVING_STATUSES:
        raise ServingVersionError(
            f"{model_version} は {found.status} です。配信中の版と同じ名前では置きません"
            "（確かめるだけなら --out に書き出す）"
        )


def upload_artifact(
    source: PutsModels, model_version: str, path: str, body: bytes, content_type: str
) -> None:
    """成果物を `models` に置く。**置く直前にも登録簿を引く。**

    当てはめる前に 1 度見ていても、当てはめの数分のあいだに昇格されることがある。
    **置くのはここだけ**にして、引き忘れた経路を作らない。
    """
    refuse_serving(source, model_version)
    source.upload(MODEL_BUCKET, path, body, content_type)


def load(source: ReadsModels, registered: Registered) -> Predictor:
    """成果物を読んで配信用の口にする。**持っている版なら取り直さない。**"""
    cached = _take(registered.model_version)
    if cached is not None:
        return cached
    predictor = _fetch(source, registered)
    _keep(registered.model_version, predictor)
    return predictor


def retain(versions: Collection[str]) -> None:
    """**その周期に使う版だけを残す**（W6-02、契約 31）。退役した版・下ろした版を捨てる。

    推論は周期の初めに active と shadow の版を渡す。捨てるのはキャッシュからの参照だけで、
    別の周期がいま使っている口は、使い終わるまで生きている。
    """
    with _CACHE_LOCK:
        for unused in [one for one in _CACHE if one not in versions]:
            del _CACHE[unused]


def _take(model_version: str) -> Predictor | None:
    """持っていれば返し、**使った順の最後へ回す**（上限で捨てる順が、使った順になる）。"""
    with _CACHE_LOCK:
        found = _CACHE.pop(model_version, None)
        if found is not None:
            _CACHE[model_version] = found
        return found


def _keep(model_version: str, predictor: Predictor) -> None:
    """持つ。**上限を超えたら、いちばん長く使っていない版から捨てる**（`CACHE_LIMIT`）。"""
    with _CACHE_LOCK:
        _CACHE[model_version] = predictor
        for oldest in list(_CACHE)[: max(0, len(_CACHE) - CACHE_LIMIT)]:
            del _CACHE[oldest]


def _fetch(source: ReadsModels, registered: Registered) -> Predictor:
    """成果物を Storage から取って組み立てる。**無ければ止める**（代わりをでっち上げない）。"""
    body = source.download(MODEL_BUCKET, registered.artifact_path)
    if body is None:
        raise MissingArtifactError(f"成果物がありません: {registered.model_version}")
    return _build(registered, body)


def reads_profile(predictor: Predictor) -> bool:
    """**`prof_*` を読むモデルか**（W6 の契約 33）。成果物で決める。**種類の分岐はここだけ。**

    B3 は読まない（読むのは 6 列と台数。`BaselinePredictor` の注記）。LightGBM は成果物の
    `columns` に `prof_*` があれば読む（v4 以降）。**知らない種類は「読む」とみなす**——
    推論はプロファイルを読めなかった周期にそれを配らないので、分からないときは配らない側に倒す。
    """
    if isinstance(predictor, BaselinePredictor):
        return False
    if isinstance(predictor, lightgbm.LightGbmPredictor):
        return _reads_profile_columns(predictor.artifact)
    if isinstance(predictor, composite.CompositePredictor):
        # **全セル B3 の形は読まない**（森を歩かない）。だから止めずに配れる（契約 33）
        return predictor.walks_forest and _reads_profile_columns(predictor.artifact.lightgbm)
    return True


def _reads_profile_columns(artifact: lightgbm.LightGbmArtifact) -> bool:
    return any(name in PROFILE_COLUMNS for name in artifact.columns)


def reads_added(predictor: Predictor) -> bool:
    """**版で足す列（v5 の FL・LG）を読む形か。** 分からない種類は「読む」とみなす（`reads_profile`
    と同じ理由）。**全セル B3 の合成器は読まない**ので、列を作れなかった周期も止めずに配れる。"""
    if isinstance(predictor, BaselinePredictor):
        return False
    if isinstance(predictor, lightgbm.LightGbmPredictor):
        return bool(feature_sets.families_for(predictor.feature_set))
    if isinstance(predictor, composite.CompositePredictor):
        return predictor.walks_forest and bool(feature_sets.families_for(predictor.feature_set))
    return True


def for_cycle(predictor: Predictor, profile_read: bool) -> Predictor:
    """その周期に配る形。**プロファイルを読めなかった周期、合成器は全セル B3 にする**（契約 33）。
    v5 の森の合成器は、足す列を作れなかった周期もここを通る（`jobs/infer.py` の `form_for`）。

    LightGBM 単体はそのまま返す——推論が止める（`prof_*` を読む版は、読めなかった周期に
    配らない）。B3 はそもそも `prof_*` を読まない。**版の名前は変えない**（記録に残るのは
    合成器の版で、全セル B3 だったことは `detail.composite.route` に出る）。
    """
    if profile_read or not isinstance(predictor, composite.CompositePredictor):
        return predictor
    return predictor.b3_only()


def cycle_detail(predictor: Predictor, system_id: str, table: pa.Table) -> dict[str, object] | None:
    """合成器を配った周期の `detail.composite`。**合成器でなければ None**（欄ごと出さない）。

    `route` は `gated`（門のとおり）か `b3_only`（全セル B3）、`forest_rows` はターゲットごとの
    森を歩いた行の数（費用の材料。W6 プラン §6.8 の「設計の補い」の 8）。
    """
    if not isinstance(predictor, composite.CompositePredictor):
        return None
    walks = predictor.walks(system_id, table)
    return {
        "route": predictor.route,
        "forest_rows": {name: int(rows.sum()) for name, rows in walks.items()},
    }


def _build(registered: Registered, body: bytes) -> Predictor:
    """`kind` で読み方を分ける。**分岐はここだけ。**"""
    predictor = _read(registered, body)
    _refuse_a_lying_row(registered, predictor.feature_set)
    if registered.kind in STRICT_FEATURE_KINDS:
        _refuse_unservable(predictor.feature_set, registered.model_version)
    return predictor


def _read(registered: Registered, body: bytes) -> Predictor:
    if registered.kind == BASELINE_KIND:
        return BaselinePredictor(artifact=baseline_from_bytes(body))
    if registered.kind == LIGHTGBM_KIND:
        return lightgbm.to_predictor(lightgbm.from_bytes(body))
    if registered.kind == COMPOSITE_KIND:
        return composite.to_predictor(composite.from_bytes(body))
    raise UnknownModelError(f"知らない kind です: {registered.kind}")


def _refuse_a_lying_row(registered: Registered, model_feature_set: str) -> None:
    """**登録簿と成果物が食い違ったら止める**（種類によらず）。

    `model_versions.feature_set` は問い合わせ用の写しで、**正は成果物**である。
    食い違うのは登録の誤りで、放っておくと「登録簿を見て安心したのに、配っている
    ものは別」という状態になる。
    """
    if registered.feature_set != model_feature_set:
        raise FeatureSetMismatchError(
            f"{registered.model_version}: 登録簿は {registered.feature_set}、"
            f"成果物は {model_feature_set} と言っています"
        )


def _refuse_unservable(model_feature_set: str, model_version: str) -> None:
    """**森は、推論が列を作れる版でなければ配らない**（CLAUDE.md §2 の原則 4）。

    森は版の列をすべて読むので、版が違えば「同じ名前で意味の違う列」を見る
    （v1 は容量まわり、v2 は `minutes_since_last_change`、v3 は天気、v4 はプロファイル）。
    **例外は出ず、確率だけが静かに変わる。** 配れるのは、いまの版（v4）と、その後ろに列を足した
    v5（推論が `jobs/serving_columns.py` で足す）だけ——**知らない版と、測るだけの版は配らない**
    （`feature_sets.FeatureSet.placeable`）。

    ベースラインには掛けない。あちらが読むのは 6 列（システム・ポート・日・水平・
    日内分・目標の曜日種別）で、**v0 から v4 まで 1 つも変わっていない**。
    「特徴量の表を読むモデルだけが版に縛られる」という区別である。
    """
    known = feature_sets.FEATURE_SETS.get(model_feature_set)
    if known is None or not known.placeable:
        servable = "・".join(feature_sets.placeable_names())
        raise FeatureSetMismatchError(
            f"{model_version} は feature_set {model_feature_set} で当てはめたもので、"
            f"いま作って配れるのは {servable} です"
        )
