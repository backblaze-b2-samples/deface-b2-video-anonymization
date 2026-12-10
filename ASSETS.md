# Assets

Every image and video file in this repository. The example footage was rendered for this sample
from four StyleGAN-generated portraits of people who do not exist, published on Wikimedia Commons
in the public domain. A synthetic depot background and sensor-like noise were added with numpy,
Pillow and ffmpeg. No real person appears in any file.

| path | source | license | real_person |
|---|---|---|---|
| examples/raw/depot-north/cam1-entrance.mp4 | own output: 1280x720, 25 fps, 5 s clip rendered from [Man 2.jpg](https://commons.wikimedia.org/wiki/File:Man_2.jpg) and [Woman 1.jpg](https://commons.wikimedia.org/wiki/File:Woman_1.jpg) (StyleGAN, public domain) | own output | no |
| examples/raw/depot-north/badge-check-0001.jpg | own output: 1280x720 still rendered from [Woman 1.jpg](https://commons.wikimedia.org/wiki/File:Woman_1.jpg), [This Person Does Not Exist example.jpg](https://commons.wikimedia.org/wiki/File:This_Person_Does_Not_Exist_example.jpg) and [Man 2.jpg](https://commons.wikimedia.org/wiki/File:Man_2.jpg) (StyleGAN, public domain) | own output | no |
| examples/raw/depot-south/cam2-loading-bay.mp4 | own output: 1920x1080, 30 fps, 10 s clip rendered from [This Person Does Not Exist example.jpg](https://commons.wikimedia.org/wiki/File:This_Person_Does_Not_Exist_example.jpg) and [GAN Mensch StyleGAN2.png](https://commons.wikimedia.org/wiki/File:GAN_Mensch_StyleGAN2.png) (StyleGAN2, public domain) | own output | no |
| examples/raw/depot-south/empty-bay-0002.jpg | own output: 1280x720 still of the synthetic background, no people | own output | no |
