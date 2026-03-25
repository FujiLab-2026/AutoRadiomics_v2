"""
converter.py — DICOM → NRRD変換（二値化・Zクロップ）

患者ごとに原画像とマスクシリーズをNRRD形式に変換する。
マスクは HU > threshold で二値化し、全マスクのunionでZクロップを行う。
"""

import os
import json
import datetime
import numpy as np
import SimpleITK as sitk


def read_dicom_series(dicom_folder):
    """DICOMシリーズを3Dボリュームとして読み込む"""
    reader = sitk.ImageSeriesReader()
    dicom_files = reader.GetGDCMSeriesFileNames(dicom_folder)
    if not dicom_files:
        raise RuntimeError(f"DICOMファイルが見つかりません: {dicom_folder}")
    reader.SetFileNames(dicom_files)
    image = reader.Execute()
    return image


def check_spatial_consistency(original, mask_image, tolerance):
    """原画像とマスクの空間整合性をチェックする"""
    errors = []

    # Spacing
    orig_sp = original.GetSpacing()
    mask_sp = mask_image.GetSpacing()
    for i, (o, m) in enumerate(zip(orig_sp, mask_sp)):
        if abs(o - m) > tolerance['spacing']:
            errors.append(f"Spacing[{i}]: original={o}, mask={m}")

    # Origin
    orig_or = original.GetOrigin()
    mask_or = mask_image.GetOrigin()
    for i, (o, m) in enumerate(zip(orig_or, mask_or)):
        if abs(o - m) > tolerance['origin']:
            errors.append(f"Origin[{i}]: original={o}, mask={m}")

    # Direction
    orig_dir = original.GetDirection()
    mask_dir = mask_image.GetDirection()
    for i, (o, m) in enumerate(zip(orig_dir, mask_dir)):
        if abs(o - m) > tolerance['direction']:
            errors.append(f"Direction[{i}]: original={o}, mask={m}")

    return errors


def binarize_mask(image, threshold):
    """HU > threshold のボクセルを1、それ以外を0とするバイナリマスクを生成する"""
    binary = image > threshold
    binary = sitk.Cast(binary, sitk.sitkUInt8)
    return binary


def compute_z_crop_range(binary_masks):
    """全マスクのunionでROIが存在するZ範囲を計算する"""
    z_size = binary_masks[0].GetSize()[2]
    keep = np.zeros(z_size, dtype=bool)

    for mask in binary_masks:
        arr = sitk.GetArrayFromImage(mask)  # shape: (z, y, x)
        for z in range(arr.shape[0]):
            if arr[z].any():
                keep[z] = True

    if not keep.any():
        return None, None

    z_indices = np.where(keep)[0]
    return int(z_indices[0]), int(z_indices[-1])


def crop_image_z(image, z_min, z_max):
    """Z軸方向でクロップする"""
    size = list(image.GetSize())
    start = [0, 0, z_min]
    crop_size = [size[0], size[1], z_max - z_min + 1]
    return sitk.RegionOfInterest(image, crop_size, start)


def convert_patient(patient_info, config, output_base):
    """1患者分のNRRD変換を実行する"""
    patient_id = patient_info['patient_id']
    threshold = config['mask_threshold_hu']
    tolerance = config['spatial_tolerance']
    do_crop = config['crop_to_roi_union']

    result = {
        'status': 'success',
        'source_path': patient_info['ex_folder'],
        'original_series': None,
        'mask_series': [],
        'z_crop_range': None,
        'warnings': [],
    }

    # 原画像読み込み
    try:
        original = read_dicom_series(patient_info['original_series']['path'])
    except Exception as e:
        return {
            'status': 'skipped',
            'source_path': patient_info['ex_folder'],
            'reason': f"原画像の読み込みに失敗: {e}",
        }

    result['original_series'] = {
        'folder': patient_info['original_series']['folder'],
        'ImageType': patient_info['original_series']['ImageType'],
        'slices_total': original.GetSize()[2],
    }

    # マスク読み込み & 二値化
    binary_masks = []
    valid_mask_info = []

    for mask_info in patient_info['mask_series']:
        try:
            mask_image = read_dicom_series(mask_info['path'])
        except Exception as e:
            result['warnings'].append(
                f"{mask_info['folder']} ({mask_info['region_name']}): 読み込み失敗 - {e}"
            )
            continue

        # 空間整合性チェック
        spatial_errors = check_spatial_consistency(original, mask_image, tolerance)
        if spatial_errors:
            result['warnings'].append(
                f"{mask_info['folder']} ({mask_info['region_name']}): "
                f"空間整合性エラー - {'; '.join(spatial_errors)}"
            )
            continue

        # 二値化
        binary = binarize_mask(mask_image, threshold)
        voxel_count = int(np.sum(sitk.GetArrayFromImage(binary)))

        if voxel_count == 0:
            result['warnings'].append(
                f"{mask_info['folder']} ({mask_info['region_name']}): ROIボクセルが0個（スキップ）"
            )
            continue

        binary_masks.append(binary)
        valid_mask_info.append({
            'folder': mask_info['folder'],
            'region_name': mask_info['region_name'],
            'voxel_count': voxel_count,
            'binary': binary,
        })

    if not valid_mask_info:
        return {
            'status': 'skipped',
            'source_path': patient_info['ex_folder'],
            'reason': '有効なマスクシリーズが0個です',
        }

    # Zクロップ範囲の計算
    if do_crop:
        z_min, z_max = compute_z_crop_range(binary_masks)
        if z_min is None:
            return {
                'status': 'skipped',
                'source_path': patient_info['ex_folder'],
                'reason': '全マスクにROIが存在しません',
            }
        result['z_crop_range'] = [z_min, z_max]
    else:
        z_min = 0
        z_max = original.GetSize()[2] - 1

    # 出力ディレクトリ作成
    patient_output = os.path.join(output_base, patient_id)
    os.makedirs(patient_output, exist_ok=True)

    # 原画像をクロップして保存
    if do_crop:
        original_cropped = crop_image_z(original, z_min, z_max)
    else:
        original_cropped = original

    original_path = os.path.join(patient_output, 'original.nrrd')
    sitk.WriteImage(original_cropped, original_path, True)

    result['original_series']['slices_after_crop'] = original_cropped.GetSize()[2]

    # マスクをクロップして保存
    for info in valid_mask_info:
        if do_crop:
            mask_cropped = crop_image_z(info['binary'], z_min, z_max)
        else:
            mask_cropped = info['binary']

        mask_path = os.path.join(patient_output, f"{info['region_name']}.nrrd")
        sitk.WriteImage(mask_cropped, mask_path, True)

        result['mask_series'].append({
            'folder': info['folder'],
            'region_name': info['region_name'],
            'voxel_count': info['voxel_count'],
        })

    return result


def run_conversion(scan_result, config, output_dir):
    """全患者のNRRD変換を実行する"""
    nrrd_output = os.path.join(output_dir, 'nrrd')
    os.makedirs(nrrd_output, exist_ok=True)

    log = {
        'config': {
            'original_image_type': config['original_image_type'],
            'mask_threshold_hu': config['mask_threshold_hu'],
            'crop_to_roi_union': config['crop_to_roi_union'],
        },
        'timestamp': datetime.datetime.now().isoformat(),
        'input_path': scan_result['root_path'],
        'output_path': nrrd_output,
        'patients': {},
        'summary': {
            'total_patients': 0,
            'success': 0,
            'skipped': 0,
            'no_original': 0,
        },
    }

    patients = scan_result['patients']
    total = len(patients)

    for i, (pid, pinfo) in enumerate(sorted(patients.items()), 1):
        log['summary']['total_patients'] += 1

        # スキャン段階でスキップが決まっている患者
        if pinfo['status'] == 'skipped':
            log['patients'][pid] = {
                'status': 'skipped',
                'reason': pinfo['reason'],
            }
            log['summary']['skipped'] += 1
            print(f"[{i}/{total}] {pid} スキップ: {pinfo['reason']}")
            continue

        if pinfo['status'] == 'no_original':
            log['patients'][pid] = {
                'status': 'skipped',
                'reason': pinfo['reason'],
            }
            log['summary']['no_original'] += 1
            print(f"[{i}/{total}] {pid} スキップ: {pinfo['reason']}")
            continue

        # 変換実行
        print(f"[{i}/{total}] {pid} 変換中...")
        try:
            result = convert_patient(
                {'patient_id': pid, **pinfo},
                config,
                nrrd_output,
            )
        except Exception as e:
            result = {
                'status': 'skipped',
                'source_path': pinfo['ex_folder'],
                'reason': f"予期しないエラー: {e}",
            }

        log['patients'][pid] = result
        if result['status'] == 'success':
            log['summary']['success'] += 1
            n_masks = len(result['mask_series'])
            print(f"[{i}/{total}] {pid} 完了（マスク{n_masks}個）")
        else:
            log['summary']['skipped'] += 1
            print(f"[{i}/{total}] {pid} スキップ: {result.get('reason', '不明')}")

    # ログ保存
    log_path = os.path.join(output_dir, 'conversion_log.json')
    with open(log_path, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=2, default=str)

    return log
