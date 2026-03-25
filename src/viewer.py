"""
viewer.py — NRRD画像ビューワー

原画像にマスクをオーバーレイしてPNG画像を生成する。
変換結果の確認用。
"""

import os
import sys
import numpy as np
import SimpleITK as sitk
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap


# マスクごとの色（半透明オーバーレイ用）
MASK_COLORS = [
    [1, 0, 0],      # 赤
    [0, 1, 0],      # 緑
    [0, 0.5, 1],    # 青
    [1, 1, 0],      # 黄
    [1, 0, 1],      # マゼンタ
    [0, 1, 1],      # シアン
    [1, 0.5, 0],    # オレンジ
    [0.5, 0, 1],    # 紫
    [0, 1, 0.5],    # ティール
    [1, 0.5, 0.5],  # ピンク
    [0.5, 1, 0],    # ライム
    [0.5, 0.5, 1],  # ラベンダー
]


def load_patient_nrrd(patient_dir):
    """患者フォルダからoriginalと全マスクを読み込む"""
    original_path = os.path.join(patient_dir, 'original.nrrd')
    if not os.path.isfile(original_path):
        raise FileNotFoundError(f"original.nrrd が見つかりません: {patient_dir}")

    original = sitk.ReadImage(original_path)
    original_arr = sitk.GetArrayFromImage(original)  # (z, y, x)

    masks = {}
    for f in sorted(os.listdir(patient_dir)):
        if f.endswith('.nrrd') and f != 'original.nrrd':
            region_name = f.replace('.nrrd', '')
            mask = sitk.ReadImage(os.path.join(patient_dir, f))
            masks[region_name] = sitk.GetArrayFromImage(mask)

    return original_arr, masks


def find_best_slices(masks, n=3):
    """ROIが最も大きいスライスを各マスクから見つける"""
    slice_scores = {}
    for region, arr in masks.items():
        z_sums = arr.sum(axis=(1, 2))
        if z_sums.max() > 0:
            best_z = int(np.argmax(z_sums))
            slice_scores[region] = best_z
    return slice_scores


def generate_overview(patient_dir, output_path, window_center=40, window_width=400):
    """患者の全マスクオーバーレイ概要画像を生成する"""
    original_arr, masks = load_patient_nrrd(patient_dir)

    if not masks:
        print(f"マスクがありません: {patient_dir}")
        return

    # 各マスクのベストスライスを取得
    best_slices = find_best_slices(masks)
    region_names = sorted(masks.keys())

    # ウィンドウ処理
    w_min = window_center - window_width / 2
    w_max = window_center + window_width / 2

    n_masks = len(region_names)
    cols = min(4, n_masks)
    rows = (n_masks + cols - 1) // cols

    fig, axes = plt.subplots(rows, cols, figsize=(5 * cols, 5 * rows))
    if rows == 1 and cols == 1:
        axes = np.array([axes])
    axes = np.atleast_2d(axes)

    for idx, region in enumerate(region_names):
        r, c = divmod(idx, cols)
        ax = axes[r][c]

        # ベストスライス（またはマスクの中間スライス）
        z = best_slices.get(region, original_arr.shape[0] // 2)

        # 原画像スライス（ウィンドウ処理）
        img_slice = np.clip(original_arr[z], w_min, w_max)
        img_slice = (img_slice - w_min) / (w_max - w_min)

        ax.imshow(img_slice, cmap='gray', aspect='equal')

        # マスクオーバーレイ
        mask_slice = masks[region][z]
        if mask_slice.any():
            color_idx = idx % len(MASK_COLORS)
            overlay = np.zeros((*mask_slice.shape, 4))
            overlay[mask_slice > 0] = [*MASK_COLORS[color_idx], 0.4]
            ax.imshow(overlay, aspect='equal')

        roi_voxels = int(masks[region].sum())
        ax.set_title(f'{region}\nslice={z}, ROI={roi_voxels}vox', fontsize=10)
        ax.axis('off')

    # 余ったセルを非表示
    for idx in range(n_masks, rows * cols):
        r, c = divmod(idx, cols)
        axes[r][c].axis('off')

    patient_id = os.path.basename(patient_dir)
    fig.suptitle(f'Patient: {patient_id}  (WC={window_center}, WW={window_width})',
                 fontsize=14, fontweight='bold')
    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()
    return output_path


def generate_slice_view(patient_dir, output_path, slice_idx,
                        window_center=40, window_width=400):
    """指定スライスの原画像に全マスクをオーバーレイした画像を生成する"""
    original_arr, masks = load_patient_nrrd(patient_dir)

    if slice_idx < 0 or slice_idx >= original_arr.shape[0]:
        raise ValueError(
            f"スライス番号 {slice_idx} は範囲外です (0-{original_arr.shape[0]-1})"
        )

    # ウィンドウ処理
    w_min = window_center - window_width / 2
    w_max = window_center + window_width / 2
    img_slice = np.clip(original_arr[slice_idx], w_min, w_max)
    img_slice = (img_slice - w_min) / (w_max - w_min)

    fig, ax = plt.subplots(1, 1, figsize=(8, 8))
    ax.imshow(img_slice, cmap='gray', aspect='equal')

    # 全マスクをオーバーレイ
    legend_entries = []
    for idx, (region, arr) in enumerate(sorted(masks.items())):
        mask_slice = arr[slice_idx]
        if mask_slice.any():
            color_idx = idx % len(MASK_COLORS)
            overlay = np.zeros((*mask_slice.shape, 4))
            overlay[mask_slice > 0] = [*MASK_COLORS[color_idx], 0.4]
            ax.imshow(overlay, aspect='equal')
            legend_entries.append((region, MASK_COLORS[color_idx]))

    # 凡例
    if legend_entries:
        from matplotlib.patches import Patch
        patches = [Patch(facecolor=c, alpha=0.4, label=n) for n, c in legend_entries]
        ax.legend(handles=patches, loc='upper right', fontsize=9)

    patient_id = os.path.basename(patient_dir)
    ax.set_title(f'{patient_id}  slice={slice_idx}/{original_arr.shape[0]-1}')
    ax.axis('off')
    plt.tight_layout()
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    plt.close()
    return output_path


if __name__ == '__main__':
    if len(sys.argv) < 3:
        print("Usage:")
        print("  概要表示: python viewer.py <patient_nrrd_dir> <output.png>")
        print("  スライス: python viewer.py <patient_nrrd_dir> <output.png> <slice_idx>")
        sys.exit(1)

    patient_dir = sys.argv[1]
    output_path = sys.argv[2]

    if len(sys.argv) >= 4:
        slice_idx = int(sys.argv[3])
        generate_slice_view(patient_dir, output_path, slice_idx)
    else:
        generate_overview(patient_dir, output_path)

    print(f"Saved: {output_path}")
