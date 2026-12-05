# frozen_string_literal: true

# Reads Enscape's data in the open model: its lights, the scenes that show them, and material data that does not parse.
# Changes nothing. Lights are found by the "Enscape.Light" dictionary on their definition; material settings sit on
# materials, and any other Enscape dictionary on definitions, instances or the model is counted.
# args: {
#   "lights" => true,      # optional, default true: light definitions with their parsed settings, every place a light
#                          # shows (one per instance of what holds it), and per tag on a light's path the scenes showing it
#   "materials" => true,   # optional, default true: how many materials carry Enscape data, and each one that does not
#                          # parse; "full" adds the parsed settings of every one that does
#   "out" => "C:/Projects/house/enscape/info.json"   # optional: a new file for the reply; the call returns its path and counts
# }

load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')
load File.join(File.dirname(__FILE__), 'enscape_kit.rb')

kit = SUBridge::Kit
enscape = SUBridge::EnscapeKit
model = kit.model
modified_before = model.modified?
want_lights = @args.fetch('lights', true)
want_materials = @args.fetch('materials', true)

extensions = []
Sketchup.extensions.each do |extension|
  next unless extension.name =~ /enscape/i

  extensions << { name: extension.name, version: extension.version, loaded: extension.loaded? }
end

result = { model: model.path, extensions: extensions }

if want_lights
  definitions = enscape.light_definitions(model)
  result[:light_definitions] = definitions.map do |definition|
    document, error = enscape.parse(definition.get_attribute(enscape::LIGHT, enscape::LIGHT_KEY), enscape::LIGHT_ROOT)
    box = definition.bounds
    item = { definition: kit.decode_name(definition.name), instances: definition.instances.size,
             proxy_mm: [box.width, box.height, box.depth].map { |value| kit.millimetres(value) } }
    if document
      item[:type] = document.root.attributes['xsi:type']
      item[:settings] = enscape.settings(document.root)
    else
      item[:error] = error
    end
    item
  end

  tags_on_paths = []
  result[:lights] = definitions.flat_map do |definition|
    definition.instances.flat_map do |light|
      enscape.placements(light).map do |world, holders|
        tags_on_paths |= ([light] + holders).map(&:layer)
        {
          id: light.persistent_id,
          name: kit.decode_name(light.name),
          definition: kit.decode_name(definition.name),
          tag: light.layer.name,
          tags_above: holders.map { |holder| holder.layer.name },
          hidden: ([light] + holders).any?(&:hidden?),
          origin_mm: kit.point_mm(world.origin),
          axes: [world.xaxis, world.yaxis, world.zaxis].map { |axis| axis.to_a.map { |value| value.to_f.round(4) } },
          scale: kit.world_scale(world),
          held_by: holders.map { |holder| { id: holder.persistent_id, name: kit.display_name(holder) } }
        }
      end
    end
  end

  hides = lambda do |page, tag|
    return true if (page.layers || []).include?(tag)

    folders = page.respond_to?(:layer_folders) ? (page.layer_folders || []) : []
    folder = tag.respond_to?(:folder) ? tag.folder : nil
    while folder
      return true if folders.include?(folder)

      folder = folder.respond_to?(:folder) ? folder.folder : nil
    end
    false
  end

  result[:tags] = tags_on_paths.map do |tag|
    shown = []
    hidden = []
    unsaved = []
    model.pages.each do |page|
      if !page.use_hidden_layers?
        unsaved << page.name
      elsif hides.call(page, tag)
        hidden << page.name
      else
        shown << page.name
      end
    end
    { tag: tag.name, visible_now: tag.visible?, shown_in: shown, hidden_in: hidden, not_saved_in: unsaved }
  end
end

if want_materials
  carried = enscape.material_data(model)
  failing = []
  parsed = []
  carried.each do |material, text|
    document, error = enscape.parse(text, enscape::MATERIAL_ROOT)
    if error
      failing << { material: material.name, error: error, bytes: text.bytesize,
                   start: text.sub(/\A#{enscape::BOM}/, '')[0, 160] }
    elsif want_materials == 'full'
      parsed << { material: material.name, settings: enscape.settings(document.root) }
    end
  end
  result[:materials] = { with_enscape_data: carried.size, not_parsing: failing }
  result[:materials][:settings] = parsed if want_materials == 'full'
end

# The first survey ever made looked only here and found nothing: material settings sit on materials.
elsewhere = { definitions: Hash.new(0), instances: Hash.new(0), model: [] }
(model.attribute_dictionaries || []).each { |dictionary| elsewhere[:model] << dictionary.name if dictionary.name =~ /enscape/i }
model.definitions.each do |definition|
  (definition.attribute_dictionaries || []).each do |dictionary|
    elsewhere[:definitions][dictionary.name] += 1 if dictionary.name =~ /enscape/i && dictionary.name != enscape::LIGHT
  end
  definition.instances.each do |instance|
    (instance.attribute_dictionaries || []).each do |dictionary|
      elsewhere[:instances][dictionary.name] += 1 if dictionary.name =~ /enscape/i
    end
  end
end
result[:other_enscape_data] = elsewhere
result[:modified] = { before: modified_before, after: model.modified? }

if @args['out']
  counts = { light_definitions: (result[:light_definitions] || []).size, lights: (result[:lights] || []).size }
  if result[:materials]
    counts[:materials_with_enscape_data] = result[:materials][:with_enscape_data]
    counts[:materials_not_parsing] = result[:materials][:not_parsing].map { |item| item[:material] }
  end
  kit.write_json(@args['out'], result).merge(counts)
else
  result
end
