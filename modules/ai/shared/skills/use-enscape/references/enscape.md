# Enscape in a SketchUp model

Everything here was read through the bridge on Enscape 4.21 (4.21.0.1088) with SketchUp 2026.1 for Windows. Nothing was seen on macOS. A claim nobody tested says "not verified".

Contents: how Enscape keeps its data; what was seen and what was not; light types; placing copies; the start failure.

## How Enscape keeps its data

**No scripting API.** `Sketchup.extensions` lists the extension as `Enscape For SketchUp` with its version. Its Ruby module `Enscape` held observers and helpers only (`AppObserver`, `ModelObserver`, `SelectionObserver`, `MaterialsObserver`, `PagesObserver`, `LayerHelperClass`, `PolygonMesh`, `CSharp_Marker`). Nothing in it creates a light, sets a property or starts a render, and the render window cannot be seen from a remote session.

**Lights are components.** Their definitions carry the attribute dictionary `Enscape.Light`; the two seen were named `Enscape.PointLight` and `Enscape.LinearLight`. Its key `LightData` holds XML:

```xml
<SketchupLight ... xsi:type="SketchupPointLight"><Luminosity>163.348350798137</Luminosity><LightSourceRadius>0.07868852459016393</LightSourceRadius></SketchupLight>
```

A point light holds `Luminosity` and `LightSourceRadius`; a linear light (`SketchupLinearLight`) holds `Luminosity` and `Length`. Their units are not verified. The settings sit on the definition, so every instance shares them.

**In SketchUp a light shows as a proxy.** A point light showed as a white sphere about 190 mm across, wider than the 160 mm shade it sat in. A linear light's proxy measured 50.8 x 61.4 x 50.8 mm. That the sphere's size follows the light's intensity comes from vendor blog posts and is not verified.

**Material settings sit on materials**, in the dictionary `Enscape.Material`, key `MaterialData`. A first survey looked for Enscape data on definitions and instances and found nothing. The text is XML that begins with a byte order mark; strip it before parsing. One sound text had this shape:

```xml
<?xml version="1.0" encoding="utf-8"?>
<SketchupMaterial xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" Version="4">
  <Type>GENERIC</Type>
  <DoubleSided>false</DoubleSided>
  <Opacity>1</Opacity>
  <DiffuseColor>#FFFFFF</DiffuseColor>
  <ImageFade>1</ImageFade>
  <EmissiveColor>#000000</EmissiveColor>
  <EmissiveStrength>0</EmissiveStrength>
  <TintColor>#FFFFFF</TintColor>
  <Roughness>0.9</Roughness>
  <BumpAmount>0</BumpAmount>
  <NormalMapIntensity>1</NormalMapIntensity>
  <Metallic>0</Metallic>
  <Specular>0.5</Specular>
  <IndexOfRefraction>0</IndexOfRefraction>
  <IsSolidGlass>false</IsSolidGlass>
  <BumpMapType>NORMAL</BumpMapType>
  <TextureWidth>0</TextureWidth>
  <TextureHeight>0</TextureHeight>
  <DiffuseTexture>
    <Source>SKETCHUP</Source>
    <Filepath>the texture image's absolute path</Filepath>
  </DiffuseTexture>
  <!-- bump and roughness texture blocks followed, of the same kind -->
</SketchupMaterial>
```

The values are one material's, not defaults. A plugin that applies materials may keep its own dictionary on each one, with the time it applied it: that names who wrote the data.

## What was seen and what was not

| Claim | Status |
|---|---|
| instances of the user's light definition render as lights | not confirmed outright: the user kept working with the copies over several sessions and asked for more, but no record shows a copy seen lit |
| settings sit on the definition, so copies change together | seen in the data; told to the user, not contradicted |
| Enscape reads `MaterialData` rewritten by a script | seen: Enscape started after the repair (its log) |
| a light on a hidden tag does not render | not verified |
| the proxy's sphere shows only in SketchUp, not in the render | not verified |
| a light inside a closed shade needs a translucent material to get out | not verified in a render |
| self-illumination set by writing `EmissiveStrength` | not tried: the user sets it in Enscape |
| IES profiles | not tried |

## Light types

The types named while this was learned were sphere (point), spot, linear and disk; only point and linear lights were seen in a model, so the data of a spot or disk light is not known. A type can be copied only after the user has placed one of it, which is why the work starts with "place one light of each type". Which type suits which fixture is the user's call.

## Placing copies

- **Relative pose.** `enscape_copy_light` takes the sample's place relative to its fixture, `inverse(fixture) * sample` in world coordinates, and applies it to each host. It fits hosts that are copies of the sample's fixture. A host scaled differently passes its scale to the copy (the reply's `scale`); whether Enscape reads an instance's scale is not verified.
- **Fixtures of different shapes.** Relative pose does not fit them. Point lights went on each pendant's axis, at the same fraction of the shade's height as the sample (54% in that model), measured from the pendant's geometry, and were copied with `at`.
- **The tag.** Either each host's tag, so the light shows and hides with its fixture, or one tag for every light, in a tag folder, shown only in the scenes meant for rendering. With the second, every light added afterwards must go on that tag too. The user's own first light sat on the default tag.
- **A proxy larger than a small shade** was left as it was, not shrunk.
- **An upright fixture.** A linear light runs along its local y axis: a vertical one the user placed had its y axis at `[0, 0, -1]` and was about 60 mm long. Upright copies were placed with `Geom::Transformation.axes(point, X_AXIS, Z_AXIS.reverse, Y_AXIS)`, which is `"axes": [[1, 0, 0], [0, 0, -1], [0, 1, 0]]` in `at`.
- **A light inside a lamp.** A bulb's material was made translucent (alpha 0.5) so the light inside could get out, and a light sat in an opaque body behind translucent lenses so it left only up and down. Neither was checked in a render. The bulb's glow was left to the user's self-illumination setting.
- **Fixtures that move** take their lights along: lights were moved with their sconces, keeping their pose to them.

## The start failure

**The message.** Enscape said it could not be started. The licence session opened and the renderer started; then the renderer log had `FATAL | Failed to open renderer window`, and the next line `System.Exception: '<', hexadecimal value 0x3C, is an invalid attribute character. Line 2, position 186.`, thrown from `Enscape.Sketchup.Plugin.Materials.SerializedMaterialAttributeSerializer.Deserialize` inside `SketchupMaterialParser.ParseAllMaterialsAndTextures`. Enscape reads every material as it starts, so one bad material stops it. The same error was in the logs of five days over eight weeks: it does not go away by itself. The graphics card, its driver and Vulkan were all fine.

**The logs.** `%LOCALAPPDATA%/Enscape/Logs/Enscape.RendererHost/Enscape.RendererHost_<date>_<time>_<pid>.log`. A good start logs `Enscape started`. Other Enscape folders on Windows: `%APPDATA%/Enscape`, `C:/ProgramData/Enscape`, `Documents/Enscape`. `enscape_logs.py` reads the first folder.

**The scan.** `require 'rexml/document'` works in SketchUp 2026's Ruby. Parse every `MaterialData` after stripping the byte order mark and list those that raise: 2 of 50 raised `Missing attribute value end quote: <xmlns:xsd>`. `enscape_info` runs this scan. A text REXML accepts may still fail in Enscape: not verified.

**What was broken.** Both texts had lost their head: everything from inside the `xmlns:xsd` value up to the middle of the diffuse texture's path, so the namespaces, `Version`, every scalar setting and the opening of `<DiffuseTexture>`. The tail, from the rest of that path through the diffuse, bump and roughness texture blocks, was intact. No intact copy existed anywhere.

**The repair.**

1. Keep the intact tail as it is.
2. Rebuild the lost head with the layout and values of a sound material that the same writer produced in the same model.
3. Parse the result before writing anything.
4. Back up the original texts to a new file that refuses to overwrite.
5. Write every repaired material in one undo step, and do not save.
6. Scan every material again: all 50 parsed.
7. The user saved; the next renderer log had `Enscape started` and no `FATAL`.

`enscape_material_write` does steps 3 to 6 for one material. It adds the byte order mark when the new text lacks one, since every text seen had it; whether Enscape needs it is not verified.

**The writer.** A plugin that applies manufacturers' materials wrote the broken data when it applied two of them; its own dictionary on each recorded when. Reapplying its materials, or applying new ones, can break them again. When Enscape fails again with the same message, run the scan before suspecting the graphics card.
