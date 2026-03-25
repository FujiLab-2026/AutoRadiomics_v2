"""
main.py --- AutoRadiomics パイプライン エントリーポイント

使い方:
  # スキャンのみ（結果をJSONで出力）
  python src/main.py scan --input <DICOM_FOLDER> [--config config/default.yaml]

  # NRRD変換（Phase 1）
  python src/main.py convert --input <DICOM_FOLDER> --output <OUTPUT_DIR> [--config config/default.yaml] [--rename SE2=腫瘍 SE3=非腫瘍部]

  # 特徴量抽出（Phase 2）
  python src/main.py extract --nrrd <NRRD_DIR> --output <OUTPUT_DIR> [--params config/radiomics_params.yaml]

  # 全パイプライン（Phase 1 + 2）
  python src/main.py run --input <DICOM_FOLDER> --output <OUTPUT_DIR> [--config config/default.yaml] [--params config/radiomics_params.yaml] [--rename SE2=腫瘍 SE3=非腫瘍部]
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scanner import load_config, scan_dicom_folder
from converter import run_conversion
from extractor import run_extraction
from notebook_generator import generate_view_nrrd_notebook


def parse_rename_args(rename_list):
    """--rename SE2=腫瘍 SE3=非腫瘍部 形式のリストを辞書に変換する"""
    if not rename_list:
        return {}
    name_map = {}
    for item in rename_list:
        if '=' not in item:
            print(f"警告: --rename の書式が不正です（無視します）: {item}", file=sys.stderr)
            continue
        key, val = item.split('=', 1)
        name_map[key] = val
    return name_map


def apply_rename(scan_result, name_map):
    """スキャン結果の領域名をリネームする"""
    if not name_map:
        return
    for pid, pinfo in scan_result['patients'].items():
        for mask in pinfo['mask_series']:
            if mask['region_name'] in name_map:
                mask['region_name'] = name_map[mask['region_name']]


def cmd_scan(args):
    config = load_config(args.config)
    result = scan_dicom_folder(args.input, config)
    if args.rename:
        apply_rename(result, parse_rename_args(args.rename))
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


def cmd_convert(args):
    config = load_config(args.config)
    scan = scan_dicom_folder(args.input, config)
    if args.rename:
        apply_rename(scan, parse_rename_args(args.rename))
    conv_log = run_conversion(scan, config, args.output)
    nrrd_dir = os.path.join(args.output, 'nrrd')
    generate_view_nrrd_notebook(nrrd_dir)
    print(json.dumps(conv_log['summary'], ensure_ascii=False, indent=2))


def cmd_extract(args):
    ext_log = run_extraction(args.nrrd, args.params, args.output)
    if ext_log:
        print(json.dumps(ext_log['regions'], ensure_ascii=False, indent=2))
        if ext_log['errors']:
            print("\nエラー:")
            for e in ext_log['errors']:
                print(f"  {e['patient_id']} x {e['region']}: {e['error']}")


def cmd_run(args):
    config = load_config(args.config)
    scan = scan_dicom_folder(args.input, config)
    if args.rename:
        apply_rename(scan, parse_rename_args(args.rename))

    # Phase 1
    print("=" * 60)
    print("  Phase 1: NRRD変換")
    print("=" * 60)
    conv_log = run_conversion(scan, config, args.output)
    nrrd_base = os.path.join(args.output, 'nrrd')
    generate_view_nrrd_notebook(nrrd_base)
    print(json.dumps(conv_log['summary'], ensure_ascii=False, indent=2))

    # Phase 2
    print("\n" + "=" * 60)
    print("  Phase 2: pyradiomics特徴量抽出")
    print("=" * 60)
    radiomics_output = os.path.join(args.output, 'radiomics')
    ext_log = run_extraction(nrrd_base, args.params, radiomics_output)

    print("\n" + "=" * 60)
    print("  完了")
    print("=" * 60)
    if ext_log:
        print(json.dumps(ext_log['regions'], ensure_ascii=False, indent=2))
        if ext_log['errors']:
            print("\nエラー:")
            for e in ext_log['errors']:
                print(f"  {e['patient_id']} x {e['region']}: {e['error']}")


def main():
    parser = argparse.ArgumentParser(description='AutoRadiomics パイプライン')
    subparsers = parser.add_subparsers(dest='command', required=True)

    # デフォルトパス
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    default_config = os.path.join(base_dir, 'config', 'default.yaml')
    default_params = os.path.join(base_dir, 'config', 'radiomics_params.yaml')

    # scan
    p_scan = subparsers.add_parser('scan', help='DICOMフォルダをスキャン')
    p_scan.add_argument('--input', required=True, help='DICOMフォルダのパス')
    p_scan.add_argument('--config', default=default_config, help='設定ファイル')
    p_scan.add_argument('--rename', nargs='*', help='領域名リネーム (例: SE2=腫瘍 SE3=非腫瘍部)')

    # convert
    p_conv = subparsers.add_parser('convert', help='NRRD変換 (Phase 1)')
    p_conv.add_argument('--input', required=True, help='DICOMフォルダのパス')
    p_conv.add_argument('--output', required=True, help='出力ディレクトリ')
    p_conv.add_argument('--config', default=default_config, help='設定ファイル')
    p_conv.add_argument('--rename', nargs='*', help='領域名リネーム')

    # extract
    p_ext = subparsers.add_parser('extract', help='特徴量抽出 (Phase 2)')
    p_ext.add_argument('--nrrd', required=True, help='NRRDフォルダのパス')
    p_ext.add_argument('--output', required=True, help='出力ディレクトリ')
    p_ext.add_argument('--params', default=default_params, help='pyradiomicsパラメータファイル')

    # run (全パイプライン)
    p_run = subparsers.add_parser('run', help='全パイプライン実行 (Phase 1 + 2)')
    p_run.add_argument('--input', required=True, help='DICOMフォルダのパス')
    p_run.add_argument('--output', required=True, help='出力ディレクトリ')
    p_run.add_argument('--config', default=default_config, help='設定ファイル')
    p_run.add_argument('--params', default=default_params, help='pyradiomicsパラメータファイル')
    p_run.add_argument('--rename', nargs='*', help='領域名リネーム')

    args = parser.parse_args()

    commands = {
        'scan': cmd_scan,
        'convert': cmd_convert,
        'extract': cmd_extract,
        'run': cmd_run,
    }
    commands[args.command](args)


if __name__ == '__main__':
    main()
