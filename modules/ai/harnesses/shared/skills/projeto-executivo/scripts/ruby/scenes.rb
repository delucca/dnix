# frozen_string_literal: true

# Creates drawing scenes in the open model, inside one undoable operation. A scene that already exists is
# left alone unless its entry says "replace": true.
# args: { "scenes" => [ {
#   "name" => "PL 03 Layout", "description" => "PLANTA DE LAYOUT",
#   "base" => "Planta baixa",             # an existing scene to start from: its camera, section plane, tags and style
#   "view" => "top",                      # top, bottom, front, back, left, right, or keep (the current camera);
#                                         # with "base", a direction keeps the base camera's target and zoom
#   "camera" => { "eye_mm" => [0, -9000, 1500], "target_mm" => [0, 0, 1500], "up" => [0, 0, 1], "height_mm" => 3200 },
#                                         # a parallel camera given outright, in place of "view"; height_mm is how
#                                         # much of the model the view shows from top to bottom
#   "section" => { "name" => "PL", "point_mm" => [0, 0, 1500], "normal" => [0, 0, -1] },
#                                         # or { "use" => "existing plane name" }, or "none"; omitted keeps the active one
#   "tags_only" => ["arq.existente"],     # every other tag is hidden in this scene; omitted keeps current visibility
#   "tags_off" => ["mob.solto"],          # hidden on top of the current visibility
#   "style" => "DOC Linhas",              # a style already in the model
#   "replace" => false
# } ] }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
specs = kit.fetch(@args, 'scenes')
flags = PAGE_USE_CAMERA | PAGE_USE_RENDERING_OPTIONS | PAGE_USE_LAYER_VISIBILITY | PAGE_USE_SECTION_PLANES | PAGE_USE_HIDDEN
directions = {
  'top' => [Geom::Vector3d.new(0, 0, 1), Y_AXIS],
  'bottom' => [Geom::Vector3d.new(0, 0, -1), Y_AXIS],
  'front' => [Geom::Vector3d.new(0, -1, 0), Z_AXIS],
  'back' => [Geom::Vector3d.new(0, 1, 0), Z_AXIS],
  'left' => [Geom::Vector3d.new(-1, 0, 0), Z_AXIS],
  'right' => [Geom::Vector3d.new(1, 0, 0), Z_AXIS]
}

set_tags = lambda do |model, names|
  missing = names - model.layers.map(&:name)
  raise "no tag named #{missing.join(', ')}" unless missing.empty?

  model.active_layer = model.layers[0]
  model.layers.each_with_index { |tag, index| tag.visible = index.zero? || names.include?(tag.name) }
end

hide_tags = lambda do |model, names|
  missing = names - model.layers.map(&:name)
  raise "no tag named #{missing.join(', ')}" unless missing.empty?

  model.layers.each { |tag| tag.visible = false if names.include?(tag.name) }
end

open_base = lambda do |model, name|
  base = model.pages.find { |page| page.name == name }
  raise "no scene named #{name.inspect}" unless base

  options = model.options['PageOptions']
  animated = options['ShowTransition']
  options['ShowTransition'] = false
  begin
    model.pages.selected_page = base
  ensure
    options['ShowTransition'] = animated
  end
end

set_section = lambda do |model, section|
  if section == 'none'
    model.entities.active_section_plane = nil
  elsif section['use']
    plane = model.entities.grep(Sketchup::SectionPlane).find { |candidate| candidate.name == section['use'] }
    raise "no section plane named #{section['use'].inspect}" unless plane

    plane.activate
  else
    plane = model.entities.add_section_plane(kit.point3d(kit.fetch(section, 'point_mm')), Geom::Vector3d.new(*kit.fetch(section, 'normal')))
    raise 'SketchUp could not create the section plane' unless plane

    plane.name = section['name'].to_s
    plane.activate
  end
end

set_view = lambda do |model, name, framed|
  direction, up = directions.fetch(name) { raise "unknown view #{name.inspect}" }
  distance = [model.bounds.diagonal.to_f, 1.0].max * 2
  current = model.active_view.camera
  if framed && !current.perspective?
    camera = Sketchup::Camera.new(current.target.offset(direction, distance), current.target, up, false)
    camera.height = current.height
    model.active_view.camera = camera
  else
    target = model.bounds.center
    model.active_view.camera = Sketchup::Camera.new(target.offset(direction, distance), target, up, false)
    model.active_view.zoom_extents
  end
end

set_camera = lambda do |model, values|
  camera = Sketchup::Camera.new(kit.point3d(kit.fetch(values, 'eye_mm')), kit.point3d(kit.fetch(values, 'target_mm')),
                                Geom::Vector3d.new(*(values['up'] || [0, 0, 1])), false)
  camera.height = kit.inches(kit.fetch(values, 'height_mm'))
  model.active_view.camera = camera
end

kit.operation('Create drawing scenes') do |model|
  specs.map do |spec|
    name = kit.fetch(spec, 'name')
    existing = model.pages.find { |page| page.name == name }
    next({ name: name, result: 'kept: already exists' }) if existing && !spec['replace']

    open_base.call(model, spec['base']) if spec['base']
    style = nil
    if spec['style']
      style = model.styles.find { |candidate| candidate.name == spec['style'] }
      raise "no style named #{spec['style'].inspect}" unless style

      model.styles.selected_style = style unless model.styles.selected_style == style
    end
    set_tags.call(model, spec['tags_only']) if spec['tags_only']
    hide_tags.call(model, spec['tags_off']) if spec['tags_off']
    set_section.call(model, spec['section']) if spec['section']
    set_view.call(model, spec['view'], !spec['base'].nil?) unless spec['view'].nil? || spec['view'] == 'keep'
    set_camera.call(model, spec['camera']) if spec['camera']

    page = existing || model.pages.add(name, flags)
    page.update(flags) if existing
    page.use_style = style if style
    page.description = spec['description'].to_s if spec['description']
    { name: page.name, result: existing ? 'replaced' : 'created' }
  end
end
