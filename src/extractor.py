"""
extractor.py — pyradiomics特徴量抽出

NRRDフォルダから原画像×各マスクの組み合わせで特徴量を抽出し、
領域ごとにCSVファイルとして出力する。
"""

import os
import json
import logging
import datetime
import pandas as pd
from collections import defaultdict
from radiomics import featureextractor


def scan_nrrd_folder(nrrd_base):
    """NRRDフォルダを走査し、患者ごとの原画像とマスク一覧を返す"""
    patients = {}

    if not os.path.isdir(nrrd_base):
        return patients

    for patient_id in sorted(os.listdir(nrrd_base)):
        patient_dir = os.path.join(nrrd_base, patient_id)
        if not os.path.isdir(patient_dir):
            continue

        original_path = os.path.join(patient_dir, 'original.nrrd')
        if not os.path.isfile(original_path):
            continue

        masks = {}
        for f in sorted(os.listdir(patient_dir)):
            if f.endswith('.nrrd') and f != 'original.nrrd':
                region_name = f.replace('.nrrd', '')
                masks[region_name] = os.path.join(patient_dir, f)

        if masks:
            patients[patient_id] = {
                'original': original_path,
                'masks': masks,
            }

    return patients


def collect_all_regions(patients):
    """全患者のマスクから領域名一覧を収集する"""
    regions = set()
    for pinfo in patients.values():
        regions.update(pinfo['masks'].keys())
    return sorted(regions)


def run_extraction(nrrd_base, params_path, output_dir):
    """全患者×全領域の特徴量抽出を実行する"""
    # pyradiomicsのログを抑制
    logging.getLogger('radiomics').setLevel(logging.CRITICAL)

    # NRRDフォルダ走査
    patients = scan_nrrd_folder(nrrd_base)
    if not patients:
        print("NRRDフォルダに処理可能な患者がありません")
        return None

    regions = collect_all_regions(patients)
    total_patients = len(patients)

    # Extractor初期化
    extractor = featureextractor.RadiomicsFeatureExtractor(params_path)

    # 出力ディレクトリ
    os.makedirs(output_dir, exist_ok=True)

    # ログ
    log = {
        'config_path': params_path,
        'timestamp': datetime.datetime.now().isoformat(),
        'input_path': nrrd_base,
        'output_path': output_dir,
        'regions': {},
        'errors': [],
    }

    # 領域ごとに抽出
    for region in regions:
        print(f"\n--- 領域: {region} ---")
        region_data = []
        processed = 0
        skipped = 0

        # この領域のマスクを持つ患者をリストアップ
        target_patients = {
            pid: pinfo for pid, pinfo in patients.items()
            if region in pinfo['masks']
        }

        for i, (pid, pinfo) in enumerate(sorted(target_patients.items()), 1):
            image_path = pinfo['original']
            mask_path = pinfo['masks'][region]

            print(f"  [{i}/{len(target_patients)}] {pid} 抽出中...")

            try:
                features = extractor.execute(image_path, mask_path)
                # diagnostics_ で始まるキーを除外して特徴量のみ取得
                feature_dict = {'PatientID': pid}
                for key, val in features.items():
                    if not key.startswith('diagnostics_'):
                        feature_dict[key] = val
                region_data.append(feature_dict)
                processed += 1
            except Exception as e:
                error_msg = str(e)
                log['errors'].append({
                    'patient_id': pid,
                    'region': region,
                    'error': error_msg,
                })
                skipped += 1
                print(f"  [{i}/{len(target_patients)}] {pid} エラー: {error_msg}")

        # CSV保存
        if region_data:
            df = pd.DataFrame(region_data)
            csv_path = os.path.join(output_dir, f'{region}.csv')
            df.to_csv(csv_path, index=False)
            print(f"  → {csv_path} ({len(df)}患者, {len(df.columns)-1}特徴量)")

        log['regions'][region] = {
            'patients_processed': processed,
            'patients_skipped': skipped,
        }

    # ログ保存
    log_path = os.path.join(os.path.dirname(output_dir), 'extraction_log.json')
    with open(log_path, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=2, default=str)

    return log
