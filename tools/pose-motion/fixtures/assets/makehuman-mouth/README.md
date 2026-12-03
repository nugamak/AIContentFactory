# MakeHuman system mouth assets

These are the original files from the `teeth/teeth_base/` and `tongue/tongue01/` directories of the MakeHuman system asset pack. The official catalogue assigns CC0 to both. The OBJ, MHClO and MHMat files identify Data Collection AB, Joel Palmius and Jonas Hauquier as the copyright holders at the September 2020 dedication. The material files identify the two included diffuse textures by filename. The CC0 text accompanies the assets. [Official catalogue](https://static.makehumancommunity.org/assets/assetpacks/makehuman_system_assets.html) · [Official archive](https://files2.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip) · [License](LICENSE.md)

The archive inspected on 3 December 2026 was 280,737,770 bytes, with server modification date 14 April 2024. The central directory and the two selected member ranges were retrieved from the official mirror. Each extracted file passed its ZIP CRC and uncompressed-size checks. The exporter checks the SHA-256 of every runtime input before fitting it.

| Archive member filename | SHA-256 |
|---|---|
| teeth_base.obj | `f55198069e55d360c4b4cc7ecb1cc292b2c7665753ab8b65eabf46a8783f2875` |
| teeth_base.mhclo | `9edc3deff3bb97a95c791878064dd069a74a38f95ea6d9707a9ba68d888b3b5c` |
| teeth.mhmat | `3baeff72d9eb06ca16c3cff7ca2ab304216717dee247e0d88f1dc33037c8320e` |
| teeth.png | `d0afb57869c6fbb56b98f5efc4aec629ee7593e70d8dd2bfb9de923acfb65f43` |
| tongue01.obj | `12f4a6a9f85abae2ce3b4aa42d8119e1f679a437e0e89cb928ec68b29a7a1587` |
| tongue01.mhclo | `61d825899cd78ff3146fa1324118060cb44b095fae1427d408c199ade74e3c9e` |
| tongue01.mhmat | `7769df66c69b8c09a0ec713d70d8381abbb08ac82207369f5413970495cd4340` |
| tongue01_diffuse.png | `3150be398e48e8ba1feac164c3143c16c0b2e959d9ffb6155f0171f59cfb4ea9` |

The Factory exporter fits the OBJ topology to the hm08 helpers. It interprets both binding formats, including per-axis scaling of weighted offsets. The uv-mapped diffuse textures go inside the exported glTF. The tongue receives an original depth-dependent cavity tint for the fixed portrait lighting. The conversion code is specific to these pinned meshes. [MakeHuman fitting reference](https://github.com/makehumancommunity/makehuman/blob/a8bc2d54ff0ac92e78ff71431b1023eda42bf482/makehuman/shared/proxy.py#L204-L220)
