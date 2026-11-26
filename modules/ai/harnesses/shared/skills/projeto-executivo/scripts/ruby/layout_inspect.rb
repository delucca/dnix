# frozen_string_literal: true

# Reads a LayOut document: pages, layers, and what each page holds. Changes nothing.
# args: { "layout" => "C:/.../projeto-executivo-R00.layout" }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
path = kit.fetch(@args, 'layout')
raise "no LayOut document at #{path}" unless File.file?(path)

document = Layout::Document.open(path)
items = lambda do |collection|
  found = []
  collection.each { |item| found << item }
  found
end
render_names = {
  Layout::SketchUpModel::VECTOR_RENDER => 'vector',
  Layout::SketchUpModel::HYBRID_RENDER => 'hybrid',
  Layout::SketchUpModel::RASTER_RENDER => 'raster'
}

describe = lambda do |entity|
  # An entity inside a group has no layer of its own.
  instance = entity.layer_instance
  info = { kind: entity.class.name.split('::').last, layer: instance && instance.definition.name }
  begin
    info[:frame_mm] = kit.frame_mm(entity.bounds)
  rescue StandardError
    info[:frame_mm] = nil
  end
  case entity
  when Layout::SketchUpModel
    info[:scene] = entity.scenes[entity.current_scene]
    info[:perspective] = entity.perspective?
    info[:scale] = entity.perspective? ? nil : entity.scale
    info[:render] = render_names[entity.render_mode]
    info[:camera_modified] = entity.camera_modified?
    info[:tags_modified] = entity.layers_modified?
    info[:style_modified] = entity.style_modified?
  when Layout::FormattedText
    info[:text] = entity.plain_text[0, 200]
  end
  info
end

paper = document.page_info
{
  layout: path,
  paper_mm: [kit.millimetres(paper.width), kit.millimetres(paper.height)],
  layers: items.call(document.layers).map { |layer| { name: layer.name, shared: layer.shared?, locked: layer.locked? } },
  auto_text: items.call(document.auto_text_definitions).map { |definition| { name: definition.name, tag: definition.tag } },
  pages: items.call(document.pages).map do |page|
    { name: page.name, entities: items.call(page.nonshared_entities).map { |entity| describe.call(entity) } }
  end,
  shared: items.call(document.shared_entities).map { |entity| describe.call(entity) }
}
