# Depth Anything 3 inference sources

The depth_anything_3 directory contains a subset of the [official ByteDance repository](https://github.com/ByteDance-Seed/Depth-Anything-3/tree/3d835ec1a5802d64a8b8b15f817a1ab54809bfe4/src/depth_anything_3). Original copyright notices and Apache 2.0 license are included. In model/dpt.py and model/dualdpt.py the optional addict.Dict wrapper was replaced by the built-in dict. Studio calls the Small encoder, dual DPT head and camera decoder directly. No downloaded configuration is executed. Weights are a separate Model Center package.
