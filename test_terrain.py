import unittest
from shapely.geometry import LineString, mapping
from topo import slope_candidates, bank_ticks


def contour(y,z,reverse=False):
    coords=[(0,y),(20,y)]
    return dict(layer="RELIEF_CONTOURS",p={"ele":z},
                geometry=mapping(LineString(coords[::-1] if reverse else coords)))


class TerrainTests(unittest.TestCase):
    def test_only_crest_and_downhill(self):
        for reverse in [False,True]:
            items=[contour(i*2,10+i,reverse) for i in range(3)]
            (line,left),=slope_candidates(items)
            self.assertEqual(line.bounds,(0,4,20,4))
            ticks=list(bank_ticks(line,1,left))
            self.assertTrue(all(b[1]<a[1] for a,b in ticks))
            self.assertGreater(LineString(ticks[0]).length,LineString(ticks[1]).length)

    def test_gentle_or_unknown(self):
        for pair in [[contour(0,0),contour(4,1)], [contour(0,0)], [contour(0,1),contour(1,1)]]:
            self.assertFalse(list(slope_candidates(pair)))


class RasterTests(unittest.TestCase):
    def test_constant_surface_and_void(self):
        from terrain import contours
        from shapely import box
        for grid in [[[2,2],[2,2]], [[None,3],[2,4]]]:
            self.assertFalse(list(contours(dict(grid=grid,x0=908400,y0=384880),32652,box(0,0,1e7,1e7))))

    def test_continuous_interpolation(self):
        from terrain import contours
        from shapely import box
        dem=dict(grid=[[1,9],[1,9]],x0=908400,y0=384880)
        (height,line),=contours(dem,32652,box(0,0,1e7,1e7))
        self.assertEqual(height,5)
        self.assertTrue(26<line.length<30)
