"""
scanner.py — DICOMフォルダ走査 & シリーズ分類

入力フォルダを再帰走査し、各患者のシリーズを原画像/マスクに分類する。
判定はDICOMタグベース（ImageType, SeriesDescription, PatientID）で行う。
"""

import os
import re
import sys
import json
import yaml
import pydicom


def load_config(config_path):
    """設定ファイルを読み込む"""
    with open(config_path, 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)


def find_ex_folders(root_path):
    """SE*サブフォルダを持つフォルダ（=EXレベル）を再帰的に探索する"""
    ex_folders = []
    for dirpath, dirnames, filenames in os.walk(root_path):
        se_dirs = [d for d in dirnames if re.match(r'^SE\d+$', d)]
        if se_dirs:
            ex_folders.append(dirpath)
            # このフォルダ以下はさらに探索しない（SE内にSEはない）
            dirnames.clear()
    return ex_folders


def read_first_dicom(se_folder):
    """SEフォルダ内の最初のDICOMファイルを読み込む"""
    files = sorted(os.listdir(se_folder))
    for f in files:
        fpath = os.path.join(se_folder, f)
        if os.path.isfile(fpath):
            try:
                ds = pydicom.dcmread(fpath, stop_before_pixels=True)
                return ds
            except Exception:
                continue
    return None


def clean_mask_name(series_description, cleanup_pattern):
    """SeriesDescriptionからカラーコード・Creator情報を除去して領域名を取得する"""
    if not series_description or series_description.strip() == '':
        return None
    name = re.sub(cleanup_pattern, '', series_description).strip()
    if name == '':
        return None
    return name


def resolve_duplicate_names(mask_series_list):
    """同一患者内で領域名が重複した場合にサフィックスを付加する"""
    name_count = {}
    for series in mask_series_list:
        name = series['region_name']
        if name in name_count:
            name_count[name] += 1
            series['region_name'] = f"{name}_{name_count[name]}"
        else:
            name_count[name] = 1

    # 最初の出現にもサフィックスが必要か確認（2つ以上あったもの）
    duplicated = {k for k, v in name_count.items() if v > 1}
    if duplicated:
        for series in mask_series_list:
            base_name = re.sub(r'_\d+$', '', series['region_name'])
            if base_name in duplicated and series['region_name'] == base_name:
                series['region_name'] = f"{base_name}_1"

    return mask_series_list


def classify_series(ex_folder, config):
    """EXフォルダ内の全SEシリーズを原画像/マスクに分類する"""
    original_type = config['original_image_type']
    cleanup_pattern = config['mask_name_cleanup_pattern']

    se_dirs = sorted(
        [d for d in os.listdir(ex_folder) if re.match(r'^SE\d+$', d)],
        key=lambda x: int(x.replace('SE', ''))
    )

    patient_id = None
    original_series = None
    mask_series = []
    warnings = []

    for se_name in se_dirs:
        se_path = os.path.join(ex_folder, se_name)
        ds = read_first_dicom(se_path)
        if ds is None:
            warnings.append(f"{se_name}: DICOMファイルを読み込めませんでした")
            continue

        # 患者IDを取得（最初に見つかったものを使用）
        if patient_id is None:
            patient_id = getattr(ds, 'PatientID', None)

        # ImageTypeで分類
        image_type = list(getattr(ds, 'ImageType', []))

        if len(image_type) >= 2 and image_type[:2] == original_type:
            # 原画像
            if original_series is not None:
                warnings.append(
                    f"原画像が複数見つかりました: {original_series['folder']} と {se_name}"
                )
                # 複数原画像はエラーとして扱う（後でスキップ判定）
                original_series = 'MULTIPLE'
            else:
                original_series = {
                    'folder': se_name,
                    'path': se_path,
                    'ImageType': image_type,
                }
        else:
            # マスクシリーズ
            series_desc = getattr(ds, 'SeriesDescription', '')
            region_name = clean_mask_name(series_desc, cleanup_pattern)
            if region_name is None:
                # フォールバック: SEフォルダ名
                region_name = se_name

            mask_series.append({
                'folder': se_name,
                'path': se_path,
                'region_name': region_name,
                'SeriesDescription': series_desc,
            })

    # 重複領域名の解決
    if mask_series:
        mask_series = resolve_duplicate_names(mask_series)

    return {
        'patient_id': patient_id,
        'ex_folder': ex_folder,
        'original_series': original_series,
        'mask_series': mask_series,
        'warnings': warnings,
    }


def scan_dicom_folder(root_path, config):
    """DICOMフォルダ全体をスキャンし、患者ごとのシリーズ分類結果を返す"""
    ex_folders = find_ex_folders(root_path)

    if not ex_folders:
        return {'error': f'SE*フォルダが見つかりませんでした: {root_path}', 'patients': {}}

    patients = {}
    errors = []

    for ex_folder in ex_folders:
        try:
            result = classify_series(ex_folder, config)
        except Exception as e:
            errors.append({'folder': ex_folder, 'error': str(e)})
            continue

        pid = result['patient_id']
        if pid is None:
            errors.append({'folder': ex_folder, 'error': 'PatientIDが取得できませんでした'})
            continue

        # 原画像の状態を判定
        if result['original_series'] == 'MULTIPLE':
            status = 'skipped'
            reason = '原画像が複数見つかりました（手動確認が必要）'
        elif result['original_series'] is None:
            status = 'no_original'
            reason = '原画像シリーズが見つかりません'
        elif len(result['mask_series']) == 0:
            status = 'skipped'
            reason = 'マスクシリーズが0個です'
        else:
            status = 'ready'
            reason = None

        patients[pid] = {
            'status': status,
            'reason': reason,
            'ex_folder': ex_folder,
            'original_series': result['original_series'] if result['original_series'] != 'MULTIPLE' else None,
            'mask_series': result['mask_series'],
            'warnings': result['warnings'],
        }

    return {
        'root_path': root_path,
        'patients': patients,
        'scan_errors': errors,
    }


if __name__ == '__main__':
    # CLIからも単体テスト可能
    if len(sys.argv) < 3:
        print("Usage: python scanner.py <dicom_folder> <config_path>")
        sys.exit(1)

    dicom_folder = sys.argv[1]
    config_path = sys.argv[2]

    config = load_config(config_path)
    result = scan_dicom_folder(dicom_folder, config)
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
