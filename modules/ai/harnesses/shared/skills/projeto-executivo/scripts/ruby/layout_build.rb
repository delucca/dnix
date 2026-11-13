# frozen_string_literal: true

# Builds a new LayOut document from a specification and saves it under a name that does not exist yet.
# Pages follow the template's pages in order; pages beyond the template's are added at the end.
# args: {
#   "output" => "C:/.../projeto-executivo-R00.layout",
#   "template" => "C:/.../prancha-a3.layout",   # optional; without it, "paper_mm" => [420, 297]
#   "model" => "C:/.../projeto.skp",            # optional; default is the open model, which must be saved
#   "auto_text" => { "Projeto" => "..." },      # custom auto-text definitions, created when the template lacks them
#   "pages" => [ {
#     "name" => "03 Layout",
#     "viewports" => [ {
#       "scene" => "PL 03 Layout", "frame_mm" => [25, 15, 370, 230],   # x, y, width, height from the top left
#       "scale" => 50,                # 1:50; omitted keeps the scene camera, for perspectives
#       "render" => "vector",         # vector, hybrid or raster
#       "mirror" => false,            # true flips the viewport left to right, for ceiling plans
#       "title" => "PLANTA DE LAYOUT"
#     } ],
#     "texts" => [ { "text" => "...", "at_mm" => [25, 250], "size_pt" => 10 } ]
#   } ]
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
output = kit.new_file(kit.fetch(@args, 'output'))
skp = @args['model'] || kit.saved_model_path
raise "no model file at #{skp}" unless File.file?(skp)

template = @args['template']
raise "no template at #{template}" if template && !File.file?(template)

render_modes = {
  'vector' => Layout::SketchUpModel::VECTOR_RENDER,
  'hybrid' => Layout::SketchUpModel::HYBRID_RENDER,
  'raster' => Layout::SketchUpModel::RASTER_RENDER
}
items = lambda do |collection|
  found = []
  collection.each { |item| found << item }
  found
end

document = template ? Layout::Document.new(template) : Layout::Document.new
unless template
  width, height = @args['paper_mm'] || [420, 297]
  document.page_info.width = kit.inches(width)
  document.page_info.height = kit.inches(height)
end

layer = lambda do |name|
  items.call(document.layers).find { |candidate| candidate.name == name } || document.layers.add(name, false)
end
viewport_layer = layer.call('Viewports')
text_layer = layer.call('IA textos')

add_text = lambda do |page, content, at_mm, size_pt|
  anchor = Geom::Point2d.new(kit.inches(at_mm[0]), kit.inches(at_mm[1]))
  text = Layout::FormattedText.new(content, anchor, Layout::FormattedText::ANCHOR_TYPE_TOP_LEFT)
  document.add_entity(text, text_layer, page)
  # add_entity resets a style set before it, so the size goes on afterwards.
  style = text.style
  style.font_size = size_pt.to_f
  text.style = style
end

(@args['auto_text'] || {}).each do |name, value|
  definitions = document.auto_text_definitions
  definition = items.call(definitions).find { |candidate| candidate.name == name }
  definition ||= definitions.add(name, Layout::AutoTextDefinition::TYPE_CUSTOM_TEXT)
  definition.custom_text = value.to_s
end

template_pages = items.call(document.pages)
report = kit.fetch(@args, 'pages').each_with_index.map do |spec, index|
  name = kit.fetch(spec, 'name')
  page = template_pages[index] || document.pages.add(name)
  page.name = name

  viewports = (spec['viewports'] || []).map do |item|
    frame_mm = kit.fetch(item, 'frame_mm')
    viewport = Layout::SketchUpModel.new(skp, kit.frame(frame_mm))
    document.add_entity(viewport, viewport_layer, page)
    scene = kit.fetch(item, 'scene')
    scene_index = viewport.scenes.index(scene)
    raise "the model file has no scene named #{scene.inspect}: save the model after creating scenes" unless scene_index

    viewport.current_scene = scene_index
    if item['scale']
      viewport.perspective = false
      viewport.scale = 1.0 / item['scale'].to_f
      viewport.preserve_scale_on_resize = true
    end
    viewport.render_mode = render_modes.fetch(item['render'] || 'vector') { raise "unknown render mode #{item['render'].inspect}" }
    if item['mirror']
      centre = Geom::Point2d.new(kit.inches(frame_mm[0] + frame_mm[2] / 2.0), kit.inches(frame_mm[1] + frame_mm[3] / 2.0))
      viewport.transform!(Geom::Transformation2d.scaling(centre, -1.0, 1.0))
    end
    viewport.render if viewport.render_needed?

    if item['title']
      label = item['scale'] ? "#{item['title']}\nESC 1:#{item['scale']}" : item['title']
      add_text.call(page, label, [frame_mm[0], frame_mm[1] + frame_mm[3] + 3], 12)
    end
    { scene: scene, scale: item['scale'], frame_mm: kit.frame_mm(viewport.bounds) }
  end

  (spec['texts'] || []).each do |item|
    add_text.call(page, kit.fetch(item, 'text'), kit.fetch(item, 'at_mm'), item['size_pt'] || 10)
  end
  { page: name, from_template: !template.nil? && !template_pages[index].nil?, viewports: viewports }
end

document.save(output)
{ output: output, model: skp, pages: report }
