# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 osushimeister
"""Publication styling must preserve physical coordinates and measured gaps."""
import unittest
import numpy as np
from analysis import Config
from outputs import MEAN_VOLUME_LABEL,VOLUME_LABEL,figure_image,heatmap,profiles


class PlotStyleTests(unittest.TestCase):
    def test_map_labels_units_coordinates_and_missing_values(self):
        cfg = Config(rows=2,cols=3,dx=2,dy=1.5)
        grid = np.array([[0.,10.,20.],[np.nan,30.,40.]])
        fig = heatmap(cfg,grid,"coverage",smooth=False,numbers=False)
        try:
            ax,bar = fig.axes
            self.assertEqual(ax.get_xlabel(),r"$x$ (m)")
            self.assertEqual(ax.get_ylabel(),r"$y$ (m)")
            self.assertEqual(bar.get_ylabel(),"被覆率 (%)")
            np.testing.assert_allclose(ax.images[0].get_extent(),[-1,5,2.25,-.75])
            self.assertEqual(ax.get_aspect(),1.)
            self.assertTrue(np.ma.getmaskarray(ax.images[0].get_array())[1,0])
            self.assertEqual(ax.images[0].get_cmap().name,"cividis")
            self.assertEqual(ax.images[0].get_clim(),(0.,100.))
            self.assertIsNotNone(bar.get_legend())
            self.assertNotIn("横方向",ax.get_xlabel())
            self.assertNotIn("下向き",ax.get_ylabel())
        finally:
            fig.clear()

    def test_profiles_share_scale_and_remain_suitable_for_monochrome(self):
        cfg = Config(rows=3,cols=3,dx=2,dy=3)
        grid = np.array([[1.,np.nan,3.],[2.,np.nan,4.],[1.,np.nan,2.]])
        fig = profiles(cfg,grid,"volume")
        try:
            left,right = fig.axes
            self.assertEqual(left.get_ylabel(),MEAN_VOLUME_LABEL)
            self.assertEqual(left.get_ylim(),right.get_ylim())
            self.assertEqual(left.get_xlabel(),r"$x$ (m)")
            self.assertEqual(right.get_xlabel(),r"$y$ (m)")
            self.assertEqual(left.lines[0].get_color(),"black")
            self.assertEqual(left.lines[0].get_markerfacecolor(),"white")
            np.testing.assert_allclose(left.lines[0].get_xdata(),[0,2,4])
            self.assertTrue(np.isnan(left.lines[0].get_ydata()[1]))
            self.assertFalse(left.spines["top"].get_visible())
            self.assertFalse(left.spines["right"].get_visible())
            self.assertIn("(a)",left.get_title(loc="left"))
            self.assertIn("(b)",right.get_title(loc="left"))
        finally:
            fig.clear()

    def test_tick_density_is_limited_without_rounding_away_real_coordinates(self):
        cfg = Config(rows=1,cols=40,dx=.001,dy=1)
        fig = heatmap(cfg,np.full((1,40),.1),numbers=False)
        try:
            ax = fig.axes[0]
            self.assertLessEqual(len(ax.get_xticks()),6)
            self.assertTrue(np.allclose(ax.get_xticks()/.001,np.round(ax.get_xticks()/.001)))
            self.assertGreater(figure_image(fig).width,100)
        finally:
            fig.clear()

    def test_volume_colorbar_states_inverse_square_metre_units(self):
        cfg = Config(rows=2,cols=2)
        fig = heatmap(cfg,np.array([[1.,2.],[3.,4.]]),"volume")
        try:
            self.assertEqual(fig.axes[1].get_ylabel(),VOLUME_LABEL)
            self.assertIn(r"\mathrm{m}^{-2}",VOLUME_LABEL)
        finally:
            fig.clear()


if __name__=="__main__":
    unittest.main(verbosity=2)
