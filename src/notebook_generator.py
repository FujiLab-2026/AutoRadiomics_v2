"""
notebook_generator.py --- NRRD Viewer ノートブックを生成する
"""

import json
import os


def generate_view_nrrd_notebook(nrrd_dir):
    """nrrdフォルダに view_nrrd.ipynb を生成する"""

    markdown_cell = {
        "cell_type": "markdown",
        "metadata": {},
        "source": [
            "# NRRD Viewer\n",
            "原画像 + マスクオーバーレイ表示（患者ドロップダウン選択式）"
        ]
    }

    setup_cell = {
        "cell_type": "code",
        "metadata": {},
        "source": [
            "import SimpleITK as sitk\n",
            "import numpy as np\n",
            "import matplotlib.pyplot as plt\n",
            "from matplotlib.colors import ListedColormap\n",
            "from ipywidgets import interact, IntSlider, Dropdown, Output\n",
            "from pathlib import Path\n",
            "\n",
            "%matplotlib inline\n",
            "\n",
            "# nrrdフォルダ内の患者一覧を取得（サブフォルダ = 患者）\n",
            'nrrd_dir = Path(".")\n',
            'patient_dirs = sorted([d.name for d in nrrd_dir.iterdir() if d.is_dir() and (d / "original.nrrd").exists()])\n',
            'print(f"患者数: {len(patient_dirs)}")\n',
            'print(f"患者一覧: {patient_dirs}")'
        ],
        "outputs": [],
        "execution_count": None
    }

    viewer_cell = {
        "cell_type": "code",
        "metadata": {},
        "source": [
            "# マスクごとの色（半透明）\n",
            'colors = ["red", "blue", "green", "yellow", "cyan", "magenta"]\n',
            "alpha = 0.35\n",
            "\n",
            "# CTウィンドウ設定（腹部）\n",
            "wl, ww = 40, 400\n",
            "vmin, vmax = wl - ww // 2, wl + ww // 2\n",
            "\n",
            "# 現在読み込み中のデータを保持\n",
            'current = {"patient_id": None, "img_array": None, "masks": {}}\n',
            "\n",
            "def load_patient(patient_id):\n",
            '    """患者データを読み込み（キャッシュあり）"""\n',
            '    if current["patient_id"] == patient_id:\n',
            "        return\n",
            "    base_dir = nrrd_dir / patient_id\n",
            '    img = sitk.ReadImage(str(base_dir / "original.nrrd"))\n',
            '    current["img_array"] = sitk.GetArrayFromImage(img)\n',
            "    \n",
            '    mask_files = sorted(base_dir.glob("*.nrrd"))\n',
            '    mask_files = [f for f in mask_files if f.name != "original.nrrd"]\n',
            '    current["masks"] = {}\n',
            "    for f in mask_files:\n",
            "        m = sitk.ReadImage(str(f))\n",
            '        current["masks"][f.stem] = sitk.GetArrayFromImage(m)\n',
            '    current["patient_id"] = patient_id\n',
            '    print(f"読込完了: {patient_id} | shape: {current[\'img_array\'].shape} | マスク: {list(current[\'masks\'].keys())}")\n',
            "\n",
            "out = Output()\n",
            "\n",
            "def on_patient_change(change):\n",
            '    """患者ドロップダウン変更時"""\n',
            '    out.clear_output(wait=True)\n',
            '    load_patient(change["new"])\n',
            "    with out:\n",
            '        n = current["img_array"].shape[0]\n',
            '        slider = IntSlider(min=0, max=n-1, step=1, value=n//2, description="Slice Z")\n',
            "        interact(show_slice, z=slider)\n",
            "\n",
            "def show_slice(z):\n",
            '    img_array = current["img_array"]\n',
            '    masks = current["masks"]\n',
            "    mask_names = list(masks.keys())\n",
            '    patient_id = current["patient_id"]\n',
            "    n_slices = img_array.shape[0]\n",
            "\n",
            "    fig, ax = plt.subplots(1, 1, figsize=(5, 5))\n",
            '    ax.imshow(img_array[z], cmap="gray", vmin=vmin, vmax=vmax)\n',
            "    \n",
            "    for i, name in enumerate(mask_names):\n",
            "        mask_slice = masks[name][z]\n",
            "        if mask_slice.any():\n",
            "            overlay = np.ma.masked_where(mask_slice == 0, mask_slice)\n",
            "            cmap = ListedColormap([colors[i % len(colors)]])\n",
            "            ax.imshow(overlay, cmap=cmap, alpha=alpha, vmin=0.5, vmax=1.5)\n",
            "    \n",
            "    legend_handles = [\n",
            '        plt.Line2D([0], [0], marker="s", color="w", markerfacecolor=colors[i % len(colors)],\n',
            "                   markersize=12, label=name)\n",
            "        for i, name in enumerate(mask_names)\n",
            "    ]\n",
            '    ax.legend(handles=legend_handles, loc="upper right", fontsize=10)\n',
            '    ax.set_title(f"Patient {patient_id} — Slice {z}/{n_slices-1}", fontsize=12)\n',
            '    ax.axis("off")\n',
            "    plt.tight_layout()\n",
            "    plt.show()\n",
            "\n",
            "# 患者ドロップダウン\n",
            'patient_dropdown = Dropdown(options=patient_dirs, value=patient_dirs[0], description="患者ID:")\n',
            'patient_dropdown.observe(on_patient_change, names="value")\n',
            "\n",
            "# 初期表示\n",
            "load_patient(patient_dirs[0])\n",
            "display(patient_dropdown, out)\n",
            "with out:\n",
            '    n = current["img_array"].shape[0]\n',
            '    interact(show_slice, z=IntSlider(min=0, max=n-1, step=1, value=n//2, description="Slice Z"))'
        ],
        "outputs": [],
        "execution_count": None
    }

    notebook = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3"
            },
            "language_info": {
                "name": "python",
                "version": "3.8.20"
            }
        },
        "cells": [markdown_cell, setup_cell, viewer_cell]
    }

    output_path = os.path.join(nrrd_dir, "view_nrrd.ipynb")
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(notebook, f, ensure_ascii=False, indent=1)

    return output_path
