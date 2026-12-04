#!/usr/bin/env python3
"""MIDI 批量下载器（StoryBeat 音乐研究用）

支持的数据源:
  lmd-cleaned  Lakh MIDI 官方去重/裁剪子集（流行、摇滚，推荐）
  lmd-matched  Lakh MIDI 与百万歌曲库对齐子集（带歌曲元数据匹配）
  lmd-full     Lakh MIDI 全集 176,581 首
  midicaps     MidiCaps：168k MIDI + 自然语言描述 + 已抽取音乐特征（HuggingFace）
  maestro      MAESTRO v3：经典钢琴演奏 MIDI（CC BY-NC-SA，仅限研究）

用法示例:
  python midi_download.py --source lmd-cleaned
  python midi_download.py --source midicaps
  python midi_download.py --source maestro
  python midi_download.py --source lmd-matched --force

说明:
  - 下载目标默认 <脚本目录>/../data/<source>/
  - 支持断点续传（.part 文件），下载完成后自动校验和解压
  - LMD 主源为 Columbia 大学镜像，失败自动切换官方页镜像
"""

import argparse
import csv
import hashlib
import os
import shutil
import sys
import tarfile
import zipfile
from pathlib import Path

import requests
from tqdm import tqdm

# Windows GBK 控制台保护：强制 UTF-8 输出，避免进度条/中文打印崩溃
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

# 已知校验和（MAESTRO v3.0.0 MIDI zip，来自 Zenodo 存档）
MAESTRO_SHA256 = "70470ee253295c8d2c71e6d9d4a815189e35c89624b76d22fce5a019d5dde12c"

SOURCES = {
    "lmd-cleaned": {
        "kind": "tar",
        "urls": [
            "http://hog.ee.columbia.edu/craffel/lmd/clean_midi.tar.gz",
        ],
        "description": "LMD clean_midi: 官方清理子集（文件名含艺人/曲名，CC-BY 4.0）",
    },
    "lmd-matched": {
        "kind": "tar",
        "urls": [
            "http://hog.ee.columbia.edu/craffel/lmd/lmd_matched.tar.gz",
            "https://colinraffel.com/projects/lmd/lmd_matched.tar.gz",
        ],
        "description": "LMD-matched: 45,129 首与 Million Song Dataset 对齐的 MIDI",
    },
    "lmd-full": {
        "kind": "tar",
        "urls": [
            "http://hog.ee.columbia.edu/craffel/lmd/lmd_full.tar.gz",
            "https://colinraffel.com/projects/lmd/lmd_full.tar.gz",
        ],
        "description": "LMD-full: Lakh MIDI 全集 176,581 首（未经清洗）",
    },
    "midicaps": {
        "kind": "hf",
        "repo_ids": ["amaai-lab/MidiCaps", "amani-lab/MidiCaps"],
        "description": "MidiCaps: 168,385 个 MIDI + 文本描述 + 已抽取音乐特征",
    },
    "maestro": {
        "kind": "zip",
        "urls": [
            "https://storage.googleapis.com/magentadata/datasets/maestro/v3.0.0/maestro-v3.0.0-midi.zip",
        ],
        "sha256": MAESTRO_SHA256,
        "description": "MAESTRO v3: 约200小时经典钢琴演奏 MIDI（CC BY-NC-SA，仅研究用）",
    },
}


def download_with_resume(url: str, dest: Path, expected_sha256: str | None = None) -> None:
    """流式下载，支持断点续传，可选 sha256 校验。"""
    part = dest.with_suffix(dest.suffix + ".part")
    pos = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={pos}-"} if pos else {}
    for attempt in (1, 2):
        try:
            with requests.get(url, stream=True, headers=headers, timeout=(30, 300)) as r:
                if r.status_code == 416 and pos:  # 服务端不支持续传，重新开始
                    pos, headers = 0, {}
                    continue
                if r.status_code not in (200, 206):
                    raise RuntimeError(f"HTTP {r.status_code} from {url}")
                resumed = r.status_code == 206
                total = int(r.headers.get("Content-Length") or 0) + (pos if resumed else 0)
                mode = "ab" if resumed else "wb"
                with open(part, mode) as f, tqdm(
                    total=total, initial=pos if resumed else 0,
                    unit="B", unit_scale=True, desc=f"下载 {dest.name}",
                ) as bar:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        if not chunk:
                            continue
                        f.write(chunk)
                        bar.update(len(chunk))
            break
        except requests.RequestException as e:
            if attempt == 2:
                raise RuntimeError(f"下载失败: {e}") from e
            print(f"  网络错误，第 {attempt} 次重试: {e}")
    if expected_sha256:
        actual = sha256_file(part)
        if actual != expected_sha256:
            part.unlink(missing_ok=True)
            raise RuntimeError(f"sha256 校验失败\n  期望 {expected_sha256}\n  实际 {actual}")
    part.rename(dest)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_ILLEGAL_CHARS = '<>:"|?*'
_MAX_PATH_LEN = 200  # Windows 260 上限内留足余量


def _sanitize_name(name: str) -> str:
    """把 Windows 非法文件名字符替换为下划线，并去掉各组件尾随空格/点
    （Windows 落盘时本就会剥离它们；LMD 压缩包含 D:Ream、'Shakin ' 之类名称）。"""
    name = name.replace("\\", "/")
    for ch in _ILLEGAL_CHARS:
        name = name.replace(ch, "_")
    parts = [p.rstrip(" .") for p in name.split("/") if p not in ("", ".")]
    return "/".join(parts) or "__empty__"


def _target_path(dest: Path, name: str, expected_size: int | None = None) -> tuple[Path | None, str]:
    """返回 (目标路径 或 None=已存在跳过, 相对显示路径)。
    超长文件名自动截断并附 8 位 md5 保唯一；重名时加 _dupN。"""
    parent, fname = Path(name).parent, Path(name).name
    if len(str(dest / parent)) + len(fname) + 1 > _MAX_PATH_LEN:
        h = hashlib.md5(name.encode("utf-8")).hexdigest()[:8]
        budget = _MAX_PATH_LEN - len(str(dest / parent)) - 1 - 13
        if budget < 20:
            name = f"__long__{h}{Path(fname).suffix}"
        else:
            name = str(parent / f"{Path(fname).stem[:budget]}__{h}{Path(fname).suffix}")
    resolved = str((dest / name).resolve())
    if resolved.startswith("\\\\?\\"):  # 去掉 Windows 扩展长度前缀再比较
        resolved = resolved[4:]
    target = Path(resolved)
    dest_s = os.path.normcase(str(dest))
    if not os.path.normcase(resolved).startswith(dest_s + os.sep) and os.path.normcase(resolved) != dest_s:
        raise RuntimeError(f"压缩包内含危险路径: {name}")
    if target.exists():
        if expected_size is not None and target.stat().st_size == expected_size:
            return None, name
        i = 2
        while True:
            cand = target.with_name(f"{target.stem}_dup{i}{target.suffix}")
            if not cand.exists():
                return cand, name
            i += 1
    return target, name


def _write_name_map(dest: Path, name_map: dict[str, str]) -> None:
    map_path = dest / "name_map.csv"
    with open(map_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["original_name", "extracted_relative_path"])
        for original, rel in name_map.items():
            writer.writerow([original, rel])
    print(f"  原名映射已写入 {map_path}（含被截断/净化的文件名）")


def safe_extract_tar(archive: Path, dest: Path) -> None:
    dest = dest.resolve()
    written = skipped = existed = 0
    name_map: dict[str, str] = {}
    with tarfile.open(archive) as tf:
        members = tf.getmembers()
        print(f"  解压 {archive.name} -> {dest}（共 {len(members)} 项，非法字符自动净化）")
        for m in members:
            if m.isdir():
                (dest / _sanitize_name(m.name)).mkdir(parents=True, exist_ok=True)
                continue
            if not m.isfile():
                skipped += 1
                continue
            src = tf.extractfile(m)
            if src is None:
                skipped += 1
                continue
            target, disp = _target_path(dest, _sanitize_name(m.name), m.size)
            name_map[m.name] = disp
            if target is None:
                existed += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            written += 1
    parts = [f"写入 {written}", f"已存在跳过 {existed}"] if existed else [f"写入 {written}"]
    if skipped:
        parts.append(f"跳过非普通文件 {skipped}")
    print(f"  解压完成: {'，'.join(parts)}")
    _write_name_map(dest, name_map)


def safe_extract_zip(archive: Path, dest: Path) -> None:
    dest = dest.resolve()
    written = existed = 0
    name_map: dict[str, str] = {}
    with zipfile.ZipFile(archive) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        print(f"  解压 {archive.name} -> {dest}（共 {len(infos)} 个文件）")
        for info in infos:
            target, disp = _target_path(dest, _sanitize_name(info.filename), info.file_size)
            name_map[info.filename] = disp
            if target is None:
                existed += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            written += 1
    parts = [f"写入 {written}", f"已存在跳过 {existed}"] if existed else [f"写入 {written}"]
    print(f"  解压完成: {'，'.join(parts)}")
    _write_name_map(dest, name_map)


def fetch_hf(repo_ids: list[str], target: Path, pattern: str | None) -> None:
    """通过 huggingface_hub 拉取数据集（支持断点续传，逐个仓库名尝试）。"""
    try:
        from huggingface_hub import snapshot_download
        from huggingface_hub.utils import RepositoryNotFoundError, GatedRepoError
    except ImportError:
        raise RuntimeError("缺少 huggingface_hub，请先: pip install huggingface_hub")
    allow = [pattern] if pattern else None
    last_err = None
    for rid in repo_ids:
        print(f"  从 HuggingFace 下载数据集 {rid} -> {target}")
        try:
            snapshot_download(
                repo_id=rid, repo_type="dataset", local_dir=str(target),
                allow_patterns=allow, resume_download=True,
            )
            return
        except (RepositoryNotFoundError, GatedRepoError) as e:
            last_err = e
            print(f"    仓库 {rid} 不可用（{e}），尝试下一个...")
    raise RuntimeError(f"所有仓库名均不可用，最后一个错误: {last_err}")


def main() -> int:
    ap = argparse.ArgumentParser(description="MIDI 批量下载器")
    ap.add_argument("--source", required=True, choices=sorted(SOURCES),
                    help="要下载的数据源")
    ap.add_argument("--data-dir", type=Path, default=DATA_DIR,
                    help=f"下载根目录（默认 {DATA_DIR}）")
    ap.add_argument("--pattern", default=None,
                    help="HuggingFace 源的文件过滤（如 *short*），仅对 midicaps 生效")
    ap.add_argument("--force", action="store_true", help="重新下载覆盖已有文件")
    ap.add_argument("--no-extract", action="store_true", help="只下载不自动解压")
    args = ap.parse_args()

    src = SOURCES[args.source]
    print(f"==> {src['description']}")
    target = args.data_dir / args.source
    target.mkdir(parents=True, exist_ok=True)

    if src["kind"] == "hf":
        fetch_hf(src["repo_ids"], target, args.pattern)
        bundled = target / f"{args.source}.tar.gz"
        if bundled.exists() and not args.no_extract:
            safe_extract_tar(bundled, target)
        print(f"完成: {target}")
        return 0

    filename = Path(src["urls"][0]).name
    archive = target / filename
    if archive.exists() and not args.force:
        print(f"  已存在 {archive}，跳过下载（用 --force 重新下载）")
    else:
        last_err = None
        for url in src["urls"]:
            try:
                download_with_resume(url, archive, src.get("sha256"))
                break
            except RuntimeError as e:
                last_err = e
                print(f"  源失败: {url}\n    {e}")
        else:
            raise RuntimeError(f"所有下载源均失败，最后一个错误: {last_err}")

    if not args.no_extract:
        extract_dir = target
        if src["kind"] == "tar":
            safe_extract_tar(archive, extract_dir)
        else:
            safe_extract_zip(archive, extract_dir)
        print(f"  解压完成，可删除压缩包: {archive}（保留它便于校验/续传）")
    print(f"完成: {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
