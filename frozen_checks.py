# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""On-demand verification of the distributed binary and its bundled libraries."""
from pathlib import Path
import json
import sys
import traceback
import zipfile


def run_checks(report_path):
    report_path = Path(report_path).resolve()
    report_path.parent.mkdir(parents=True,exist_ok=True)
    result = {"success":False,"frozen":bool(getattr(sys,"frozen",False)),"executable":sys.executable,"checks":{}}
    root = None
    try:
        import tkinter as tk
        import numpy as np
        from PIL import Image,ImageDraw
        from analysis import Card,Config,analyze_card,coverage_grid,file_hash,volume_grid,parse_project
        from app import Application,CardEditor
        from dataclasses import replace
        from color_dialog import HeatmapColorDialog,CoverageRangeDialog
        from text_dialog import FigureTextDialog
        from heatmap_colors import DEFAULT_COLORS,color_settings
        from matplotlib.colors import to_hex
        from app_paths import demo_project,resource_dir,user_data_dir
        from outputs import export_file,heatmap
        result["python"] = sys.version
        result["resources"] = str(resource_dir())
        assert 'GNU GENERAL PUBLIC LICENSE' in (resource_dir()/'LICENSE').read_text(encoding='utf-8')
        assert 'osushimeister' in (resource_dir()/'COPYRIGHT').read_text(encoding='utf-8')
        result['checks']['gpl_license_included'] = True
        result["data_directory"] = str(user_data_dir())
        demo = demo_project()
        demo_cfg,demo_cards = parse_project(json.loads(demo.read_text(encoding="utf-8-sig")))
        result["checks"]["demo"] = len(demo_cards)==14 and demo_cfg.rows==3
        for card in demo_cards.values():
            assert (demo.parent/card.path).is_file()
        image = Image.new("RGB",(1000,520),(225,225,225))
        draw = ImageDraw.Draw(image)
        draw.rectangle((120,130,879,389),fill=(242,214,65))
        draw.rectangle((120,130,309,389),fill=(33,67,155))
        source = report_path.parent/"sample.png"
        image.save(source)
        card = Card(str(source),[[120,130],[879,130],[879,389],[120,389]],margin=0,
                    source_size=list(image.size),source_sha256=file_hash(source))
        card.coverage,*_ = analyze_card(image,card)
        assert abs(card.coverage-25)<.15,card.coverage
        result["checks"]["known_coverage"] = card.coverage
        dark = Image.new('RGB',(760,260),(121,107,32))
        ImageDraw.Draw(dark).rectangle((0,0,189,259),fill=(8,8,8))
        dark_card = Card('',[[0,0],[759,0],[759,259],[0,259]],margin=0)
        assert abs(analyze_card(dark,dark_card)[0]-25)<.15
        assert analyze_card(dark,replace(dark_card,classification_mode='blue'))[0]==0
        result['checks']['yellow_classification_dark_stains_and_legacy'] = True
        warm = Image.new('RGB',(760,260),(190,140,2))
        ImageDraw.Draw(warm).rectangle((180,100,209,129),fill=(45,34,1))
        ImageDraw.Draw(warm).rectangle((450,30,479,59),fill=(255,240,220))
        warm_card = replace(dark_card,classification_mode='local_yellow',exclude_glare=True)
        _,_,_,wet,valid = analyze_card(warm,warm_card,width=760)
        assert wet[115,195] and not valid[45,465]
        _,_,_,_,valid = analyze_card(warm,replace(warm_card,exclusion_regions=[[.5,0,1,1]]),width=760)
        assert not valid[:,500:].any()
        result['checks']['local_yellow_glare_and_manual_exclusions'] = True
        cfg = Config(rows=2,cols=2,liters=2,figure_titles={"coverage_heatmap":"","volume_profiles":"Packaging check"})
        cards = {(0,0):card}
        cov = coverage_grid(cfg,cards)
        vol = volume_grid(cfg,cov)
        assert np.isnan(cov[1,1]) and abs(float(np.nansum(vol))-2)<1e-10
        result["checks"]["nodata_and_volume"] = True
        root = tk.Tk()
        root.withdraw()
        app = Application(root)
        root.deiconify()
        root.update()
        editor = CardEditor(app,(0,0),str(source),card)
        editor.geometry('850x600+0+0')
        root.update()
        assert editor.preview() and editor.excluded_percent==0
        root.update()
        for widget in (editor.confirm_check,editor.commit_button,editor.cancel_button):
            assert widget.winfo_ismapped()
            y = widget.winfo_rooty()-editor.winfo_rooty()
            assert 0<=y and y+widget.winfo_height()<=editor.winfo_height()
        editor.destroy()
        root.withdraw()
        result['checks']['editor_confirmation_layout_and_exclusion_percent'] = True
        app.config,app.cards,app.coverage,app.volumes = cfg,cards,cov,vol
        app.show_grid()
        root.update_idletasks()
        app.show_results()
        root.update_idletasks()
        assert app.figure is not None and not root.overrideredirect()
        result["checks"]["tk_window_and_preview"] = True
        app.cell_display_button.invoke()
        assert not cfg.smooth_heatmap and app.figure.axes[0].images[0].get_array().shape==(2,2)
        app.smooth_display_button.invoke()
        assert cfg.smooth_heatmap and app.figure.axes[0].images[0].get_array().shape!=(2,2)
        app.view.set("profiles")
        app.render_result()
        assert str(app.cell_display_button.cget("state"))=="disabled"
        app.view.set("heatmap")
        app.render_result()
        app.cell_display_button.invoke()
        for kind in ("coverage","volume"):
            grid = cov if kind=="coverage" else vol
            fig = heatmap(cfg,grid,kind)
            try:
                actual = fig.axes[0].images[0].get_array()
                expected = grid if kind=="coverage" else grid/(cfg.dx*cfg.dy)
                np.testing.assert_allclose(actual.filled(np.nan),expected,equal_nan=True)
            finally:
                fig.clear()
        result["checks"]["both_heatmap_modes"] = True
        app.apply_coverage_range({'coverage_vmin':5.,'coverage_vmax':20.})
        assert app.figure.axes[0].images[0].get_clim()==(5.,20.)
        app.view.set('profiles')
        app.render_result()
        assert str(app.coverage_range_button.cget('state'))=='normal'
        assert all(ax.get_ylim()==(5.,20.) for ax in app.figure.axes)
        app.apply_coverage_range({'coverage_vmin':3.,'coverage_vmax':18.})
        assert all(ax.get_ylim()==(3.,18.) for ax in app.figure.axes)
        app.view.set('heatmap')
        app.render_result()
        assert app.figure.axes[0].images[0].get_clim()==(3.,18.)
        result['checks']['coverage_limits_shared_by_heatmap_and_profiles'] = True
        range_dialog = CoverageRangeDialog(root,cfg)
        range_dialog.reset_button.invoke()
        range_dialog.apply()
        assert range_dialog.result=={'coverage_vmin':0.,'coverage_vmax':100.}
        range_dialog.frame.destroy()
        project_file = report_path.parent/'saved-project.wsp95.json'
        app.project_path = project_file
        assert app.save_project()
        app.apply_coverage_range({'coverage_vmin':3.,'coverage_vmax':18.})
        assert app.save_project() and app.project_path==project_file
        saved_cfg,_ = parse_project(json.loads(project_file.read_text(encoding='utf-8')))
        assert (saved_cfg.coverage_vmin,saved_cfg.coverage_vmax)==(3.,18.)
        app.apply_coverage_range({'coverage_vmin':0.,'coverage_vmax':100.})
        result['checks']['project_overwrite_and_coverage_display_limits'] = True
        app.apply_heatmap_colors(dict(DEFAULT_COLORS,heatmap_colormap="viridis"))
        assert app.figure.axes[0].images[0].cmap.name=="viridis"
        custom_colors = dict(DEFAULT_COLORS,heatmap_color_mode="endpoints",heatmap_color_min="#0000ff",heatmap_color_max="#ff0000")
        app.apply_heatmap_colors(custom_colors)
        assert to_hex(app.figure.axes[0].images[0].cmap(0.))=="#0000ff"
        assert to_hex(app.figure.axes[0].images[0].cmap(1.))=="#ff0000"
        dialog = HeatmapColorDialog(root,cfg)
        dialog.reset_button.invoke()
        dialog.apply()
        assert dialog.result==DEFAULT_COLORS
        dialog.frame.destroy()
        for suffix in ("png","jpg","tiff","svg","pdf","csv","zip"):
            output = report_path.parent/("result."+suffix)
            export_file(output,cfg,cards,cov,vol)
            assert output.is_file() and output.stat().st_size>0
            if suffix=="zip":
                with zipfile.ZipFile(output) as archive:
                    project = json.loads(archive.read("experiment.wsp95.json"))
                    assert project["config"]["smooth_heatmap"] is False
                    assert json.loads(archive.read("metadata.json"))["heatmap_rendering"]=="cell_values"
                    assert project["config"]["heatmap_color_mode"]=="endpoints"
                    assert json.loads(archive.read("metadata.json"))["heatmap_colors"]==custom_colors
            result["checks"]["export_"+suffix] = output.stat().st_size
        app.palette_reset_button.invoke()
        assert color_settings(cfg)==DEFAULT_COLORS
        assert app.figure.axes[0].images[0].cmap.name=="cividis"
        result["checks"]["heatmap_colors_and_reset"] = True
        cfg.figure_text = {'coverage_heatmap':{
            'x_label':dict(text=r'測定位置 $x_i$ (m)',italic=True,size=11),
            'colorbar_label':dict(text=r'被覆率 $C=\frac{A_d}{A}$ (%)'),
            'cell_values':dict(text='{value:.2f}')},
            'volume_profiles':{'panel1_title':dict(text='(a) 横方向',italic=True)}}
        app.render_result()
        assert app.figure.axes[0].get_xlabel()==r'測定位置 $x_i$ (m)'
        assert app.figure.axes[0].xaxis.label.get_path_effects()
        text_dialog = FigureTextDialog(root,cfg,'coverage','heatmap',cov)
        assert text_dialog.preview() is not None
        text_dialog.apply()
        assert text_dialog.result['x_label']['italic']
        text_dialog.frame.destroy()
        for suffix in ('png','svg','pdf','zip'):
            output = report_path.parent/('edited-text.'+suffix)
            export_file(output,cfg,cards,cov,vol)
            assert output.stat().st_size>0
            if suffix=='zip':
                with zipfile.ZipFile(output) as archive:
                    assert json.loads(archive.read('experiment.wsp95.json'))['config']['figure_text']==cfg.figure_text
        result['checks']['editable_japanese_math_italic_text'] = True
        result["success"] = True
    except Exception:
        result["error"] = traceback.format_exc()
    finally:
        if root is not None:
            root.destroy()
        report_path.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return 0 if result["success"] else 1
