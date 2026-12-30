"""Camera-safe bounds regression (synthetic images only)."""
import unittest
from PIL import Image, ImageDraw
from app.core.nova.creative_studio.movie_render import _camera_crop

class CameraSafeCastTests(unittest.TestCase):
    def test_six_cast_members_touching_frame_edges_are_not_cropped(self):
        w, h = 960, 540
        frame = Image.new("RGB", (w, h), (0, 0, 0))
        boxes = [(0, 20, 78, 190), (140, 170, 218, 350),
                 (300, 150, 392, 310), (500, 190, 578, 350),
                 (740, 160, 820, 330), (882, 360, 960, 540)]
        draw = ImageDraw.Draw(frame)
        for idx, (l,t,r,b) in enumerate(boxes):
            draw.rectangle((l,t,r-1,b-1), fill=(60+idx*30,255,60))
        for mode in ("pan","pan_left","push","push_in","zoom","static"):
            for tick in (0,12,28,48,72,150):
                with self.subTest(mode=mode,tick=tick):
                    result = _camera_crop(frame,mode,tick,w,h,cast_bounds=boxes)
                    self.assertEqual(result.size,(w,h))
                    self.assertEqual(result.tobytes(),frame.tobytes())

    def test_centered_cast_still_allows_camera_motion(self):
        w,h=540,960
        frame=Image.new("RGB",(w,h),(15,20,40))
        draw=ImageDraw.Draw(frame)
        draw.rectangle((180,300,359,659), fill=(230,120,70))
        draw.rectangle((4,4,12,12), fill=(255,255,255))
        boxes=[(180,300,360,660)]
        zoom=_camera_crop(frame,"push",48,w,h,cast_bounds=boxes)
        self.assertEqual(zoom.size,frame.size)
        self.assertNotEqual(zoom.tobytes(),frame.tobytes())
        self.assertEqual(zoom.getpixel((270,480)),(230,120,70))

    def test_legacy_caller_without_bounds_still_moves(self):
        frame=Image.new("RGB",(960,540),(0,0,0))
        ImageDraw.Draw(frame).rectangle((300,100,500,400),fill=(255,255,255))
        result=_camera_crop(frame,"pan",48,960,540)
        self.assertEqual(result.size,frame.size)
        self.assertNotEqual(result.tobytes(),frame.tobytes())

if __name__ == "__main__":
    unittest.main()
