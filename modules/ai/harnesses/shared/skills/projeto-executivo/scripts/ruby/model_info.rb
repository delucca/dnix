# frozen_string_literal: true

# Reads the open model: tags, scenes, styles, section planes, guides and top-level objects. Changes nothing.
# args: { "limit" => 200 }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
model = kit.model
limit = (@args['limit'] || 200).to_i

tags = model.layers.map do |tag|
  folder = tag.respond_to?(:folder) && tag.folder ? tag.folder.name : nil
  { name: tag.name, folder: folder, visible: tag.visible? }
end

scenes = model.pages.each_with_index.map do |page, index|
  planes = page.respond_to?(:active_section_planes) ? (page.active_section_planes || []).map(&:name) : nil
  hidden = page.layers ? page.layers.map(&:name) : nil
  {
    index: index,
    name: page.name,
    description: page.description,
    parallel: !page.camera.perspective?,
    saves_camera: page.use_camera?,
    saves_tags: page.use_hidden_layers?,
    saves_style: page.use_rendering_options?,
    saves_section_planes: page.use_section_planes?,
    style: page.style ? page.style.name : nil,
    tags_off_default: hidden,
    section_planes: planes
  }
end

planes = model.entities.grep(Sketchup::SectionPlane).map do |plane|
  { name: plane.name, symbol: plane.symbol, active: plane.active? }
end

# A guide draws as a dashed line in every LayOut viewport that looks along it, an infinite one across the whole view.
guide_kinds = [Sketchup::ConstructionLine, Sketchup::ConstructionPoint]
count_guides = ->(entities) { entities.count { |entity| guide_kinds.any? { |kind| entity.is_a?(kind) } } }
in_definitions = model.definitions.reject(&:image?).select { |definition| definition.instances.any? }
                      .map { |definition| { definition: definition.name, guides: count_guides.call(definition.entities) } }
                      .select { |entry| entry[:guides].positive? }
top_lines = model.entities.grep(Sketchup::ConstructionLine).first(limit).map do |line|
  { at_mm: line.position.to_a.map { |value| value.to_mm.round(1) }, direction: line.direction.to_a.map { |value| value.round(3) },
    tag: line.layer.name, hidden: line.hidden? }
end
guides = {
  shown_in_current_style: !model.rendering_options['HideConstructionGeometry'],
  top_level: count_guides.call(model.entities),
  top_level_lines: top_lines,
  in_definitions: in_definitions.first(limit)
}

containers = model.entities.select { |entity| entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance) }
objects = containers.first(limit).map do |entity|
  {
    kind: entity.is_a?(Sketchup::Group) ? 'group' : 'component',
    name: entity.name,
    definition: entity.definition.name,
    tag: entity.layer.name,
    hidden: entity.hidden?,
    persistent_id: entity.persistent_id,
    bounds_mm: kit.box_mm(entity.bounds)
  }
end

{
  title: model.title,
  path: model.path,
  modified: model.modified?,
  bounds_mm: kit.box_mm(model.bounds),
  active_scene: model.pages.selected_page ? model.pages.selected_page.name : nil,
  tags: tags,
  scenes: scenes,
  styles: model.styles.map(&:name),
  section_planes: planes,
  guides: guides,
  loose_geometry: model.entities.count { |entity| entity.is_a?(Sketchup::Edge) || entity.is_a?(Sketchup::Face) },
  objects_total: containers.size,
  objects: objects
}
