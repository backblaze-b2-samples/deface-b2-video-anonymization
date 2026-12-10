# Third-party notices

This sample is MIT licensed (see [LICENSE](LICENSE)). It depends on, but does not copy, the
packages below; `uv sync` installs them from PyPI.

| Component | Use in this sample | License | Source |
|---|---|---|---|
| deface 1.5.0 | face detection and ellipse blur | MIT | https://github.com/ORB-HD/deface |
| CenterFace model (`centerface.onnx`, shipped inside the deface wheel) | face detector weights | MIT | https://github.com/Star-Clouds/CenterFace |
| onnxruntime | runs CenterFace on the CPU execution provider | MIT | https://github.com/microsoft/onnxruntime |
| onnx | loads the model for onnxruntime (deface needs it to select the onnxruntime backend) | Apache-2.0 | https://github.com/onnx/onnx |
| imageio-ffmpeg | video decode and encode through an ffmpeg binary | BSD-2-Clause | https://github.com/imageio/imageio-ffmpeg |
| ffmpeg binary bundled in the imageio-ffmpeg wheel | H.264 encoding with libx264 | **GPL** (this build includes libx264; ffmpeg itself is LGPL-2.1+ without GPL parts) | https://ffmpeg.org/legal.html |
| imageio | image read and write | BSD-2-Clause | https://github.com/imageio/imageio |
| opencv-python (deface dependency) | blur and resize | Apache-2.0 (the wheel bundles third-party libraries with their own licenses) | https://github.com/opencv/opencv-python |
| scikit-image (deface dependency) | ellipse masks | BSD-3-Clause | https://github.com/scikit-image/scikit-image |
| numpy | frame arrays | BSD-3-Clause | https://github.com/numpy/numpy |
| boto3 / botocore | Backblaze B2 through the S3-compatible API | Apache-2.0 | https://github.com/boto/boto3 |
| python-dotenv | reads `.env` | BSD-3-Clause | https://github.com/theskumar/python-dotenv |

The ffmpeg binary runs as a separate process; this sample does not link to it. If you
redistribute a bundle that includes the imageio-ffmpeg wheel, the GPL terms of that binary apply
to the binary.

## Media

The example footage under `examples/` is own output rendered from public-domain StyleGAN
portraits on Wikimedia Commons (people who do not exist). Sources per file: [ASSETS.md](ASSETS.md).

| Source portrait | License | Source |
|---|---|---|
| Man 2.jpg | Public domain | https://commons.wikimedia.org/wiki/File:Man_2.jpg |
| Woman 1.jpg | Public domain | https://commons.wikimedia.org/wiki/File:Woman_1.jpg |
| This Person Does Not Exist example.jpg | Public domain | https://commons.wikimedia.org/wiki/File:This_Person_Does_Not_Exist_example.jpg |
| GAN Mensch StyleGAN2.png | Public domain | https://commons.wikimedia.org/wiki/File:GAN_Mensch_StyleGAN2.png |
