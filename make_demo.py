# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Generate clearly labeled synthetic cards for learning the application."""
from pathlib import Path
import json
import math
import random
from PIL import Image, ImageDraw
from analysis import Card,Config,analyze_card,file_hash,project_payload


def create_demo(output_dir=None):
    folder = Path(output_dir) if output_dir is not None else Path(__file__).resolve().parent/"demo"
    folder.mkdir(exist_ok=True)
    cfg = Config(rows=3,cols=5,dy=1.5,dx=1,liters=10,name="デモ実験（模擬画像）")
    cards = {}
    rng = random.Random(95)
    for r in range(cfg.rows):
        for c in range(cfg.cols):
            if (r,c)==(2,4):
                continue
            paper = Image.new("RGB",(760,260),(243,214,71))
            draw = ImageDraw.Draw(paper)
            intensity = math.exp(-((c-2)**2/2+(r-1)**2/3))
            count = round(55+intensity*650)
            for _ in range(count):
                x,y = rng.uniform(0,760),rng.uniform(0,260)
                radius = rng.uniform(1.5,9)
                draw.ellipse((x-radius,y-radius,x+radius,y+radius),fill=(40+rng.randrange(20),65+rng.randrange(20),150+rng.randrange(25)))
            image = Image.new("RGB",(1060,560),(221,221,221))
            image.paste(paper,(150,150))
            path = folder/f"R{r+1:02d}_C{c+1:02d}.png"
            image.save(path)
            card = Card(str(path),[[150,150],[909,150],[909,409],[150,409]],
                        source_size=list(image.size),source_sha256=file_hash(path),detection="synthetic_known_corners")
            card.coverage,*_ = analyze_card(image,card)
            card.path = path.name
            cards[r,c] = card
    (folder/"demo.wsp95.json").write_text(json.dumps(project_payload(cfg,cards),ensure_ascii=False,indent=2),encoding="utf-8")
    (folder/"模擬データについて.txt").write_text(
        "このフォルダの画像はプログラムで作成した模擬画像です。実際の実験データではありません。\n"
        "demo.wsp95.jsonを開き、「確定して解析する」で操作を試せます。\n"
        "右下の1区画はno dataの例です。被覆率と付着液量の実測精度を示すものではありません。\n",
        encoding="utf-8-sig")
    return folder/"demo.wsp95.json"


if __name__=="__main__":
    print(create_demo())
