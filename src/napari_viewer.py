"""
napari_viewer.py --- napari NRRD インタラクティブビューア
患者をドロップダウンで切り替え、マスクオーバーレイ付きで表示。

使い方:
  conda run -n pyradiomics python src/napari_viewer.py <nrrdフォルダのパス>
"""

import sys
from pathlib import Path

import numpy as np
import SimpleITK as sitk
import napari
from magicgui import magicgui

# マスクの色リスト (RGBA)
MASK_COLORS = [
    [1, 0, 0, 1],      # 赤
    [0, 0.4, 1, 1],    # 青
    [0, 1, 0, 1],      # 緑
    [1, 1, 0, 1],      # 黄
    [0, 1, 1, 1],      # シアン
    [1, 0, 1, 1],      # マゼンタ
]


def find_patients(nrrd_dir):
    """nrrdフォルダ内の患者一覧を取得"""
    return sorted([
        d.name for d in nrrd_dir.iterdir()
        if d.is_dir() and (d / "original.nrrd").exists()
    ])


def load_patient(nrrd_dir, patient_id):
    """患者の原画像とマスクを読み込む"""
    base = nrrd_dir / patient_id
    img = sitk.ReadImage(str(base / "original.nrrd"))
    img_array = sitk.GetArrayFromImage(img)
    spacing = img.GetSpacing()[::-1]  # (x,y,z) -> (z,y,x)

    mask_files = sorted(base.glob("*.nrrd"))
    mask_files = [f for f in mask_files if f.name != "original.nrrd"]

    masks = {}
    for f in mask_files:
        m = sitk.ReadImage(str(f))
        masks[f.stem] = sitk.GetArrayFromImage(m)

    return img_array, masks, spacing


def main():
    if len(sys.argv) < 2:
        print("使い方: python napari_viewer.py <nrrdフォルダのパス>")
        sys.exit(1)

    nrrd_dir = Path(sys.argv[1])
    patients = find_patients(nrrd_dir)
    if not patients:
        print(f"患者データが見つかりません: {nrrd_dir}")
        sys.exit(1)

    print(f"患者数: {len(patients)}")

    viewer = napari.Viewer(title="NRRD Viewer")

    @magicgui(
        patient_id={"choices": patients, "label": "患者ID"},
        call_button="読み込み"
    )
    def switch_patient(patient_id: str):
        viewer.layers.clear()

        img_array, masks, spacing = load_patient(nrrd_dir, patient_id)

        # 原画像（腹部CTウィンドウ: WL=40, WW=400）
        viewer.add_image(
            img_array,
            name="CT",
            colormap="gray",
            contrast_limits=[-160, 240],
            scale=spacing,
        )

        # マスクをLabelsレイヤーとして追加
        for i, (name, mask_array) in enumerate(masks.items()):
            color = MASK_COLORS[i % len(MASK_COLORS)]
            color_dict = {None: [0, 0, 0, 0], 1: color}
            viewer.add_labels(
                mask_array.astype(np.int32),
                name=name,
                scale=spacing,
                opacity=0.35,
                color=color_dict,
            )

        viewer.reset_view()
        viewer.title = f"NRRD Viewer — {patient_id}"
        print(f"読込完了: {patient_id} | マスク: {list(masks.keys())}")

    viewer.window.add_dock_widget(switch_patient, area="right", name="患者選択")

    # 初期表示
    switch_patient(patients[0])

    napari.run()


if __name__ == "__main__":
    main()
