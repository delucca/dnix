# frozen_string_literal: true

# Finds groups and components by name, definition, tag, material or region, with world boxes and scale in mm.
#
# Changes nothing. The reply's "modified" holds the flag before and after the call.
#
# Every group and component down to "depth" is tested; it is listed when it passes every filter given, and at least
# one filter is required. Text filters are regular expressions, case ignored. Names are compared decoded: downloaded
# components arrive named like "=_UTF-8_Q_Caf=C3=A9_table=2Eskp_=" or "Sliding+door+2+leaves".
#
# Per object: persistent id, path of names from the top, name, definition, description, its tag and the tags of the
# groups above it, world box and size in mm (from the eight corners of its definition's box), world scale per axis,
# how many instances its definition has, hidden and locked flags, and the names of the attribute dictionaries on it
# and on its definition. Objects inside a definition that has several instances appear once per copy, with the same
# id.
#
# args: {
#   "name" => "pendant|sconce",       # the object's name, or its definition's when it has none
#   "definition" => "sink",           # the definition's name or description
#   "tag" => "^Kitchen - ",           # the object's own tag; objects inside a tagged group usually have none
#   "material" => "granite",          # the object's material, or a front or back material of a face directly in it
#   "region_mm" => [[-1000, 9000, 0], [1000, 12000, 3000]],  # a world box the object's world box overlaps
#   "depth" => 4,                     # how many levels of nesting to test; 1 is the top level
#   "limit" => 500,                   # most objects listed; "truncated" says when more matched
#   "materials" => true,              # also each object's face areas in m2 per front and back material, nested
#                                     # faces included; a face with none counts under the nearest container's
#   "file" => "C:/Projects/house/other.skp",  # optional: a saved model to search instead of the open one; its ids
#                                             # belong to a load that is undone, so they only tell objects apart
#   "out" => "C:/Projects/house/found.json"   # optional: write the result there (a new file) and reply with counts
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
model = kit.model
modified = model.modified?
pattern = ->(key) { @args[key] && Regexp.new(@args[key].to_s, Regexp::IGNORECASE) }
by_name = pattern.call('name')
by_definition = pattern.call('definition')
by_tag = pattern.call('tag')
by_material = pattern.call('material')
region = nil
if @args['region_mm']
  low, high = @args['region_mm'].map { |corner| kit.point3d(corner) }
  region = Geom::BoundingBox.new
  region.add(low, high)
end
unless by_name || by_definition || by_tag || by_material || region
  raise ArgumentError, 'give at least one of "name", "definition", "tag", "material" or "region_mm"'
end

depth_limit = (@args['depth'] || 4).to_i
limit = (@args['limit'] || 500).to_i
with_areas = @args['materials'] ? true : false
kit.new_file(@args['out']) if @args['out']
square_metre = 0.0254**2

material_name = ->(material) { material ? material.display_name : '(default)' }
face_materials = Hash.new do |cache, definition|
  names = []
  definition.entities.grep(Sketchup::Face).each do |face|
    names << face.material.display_name if face.material
    names << face.back_material.display_name if face.back_material
  end
  cache[definition] = names.uniq
end

world_box = lambda do |definition, transformation|
  box = Geom::BoundingBox.new
  local = definition.bounds
  8.times { |index| box.add(local.corner(index).transform(transformation)) } unless local.empty?
  box
end

overlaps = lambda do |box|
  !box.empty? && box.min.x <= region.max.x && box.max.x >= region.min.x && box.min.y <= region.max.y &&
    box.max.y >= region.min.y && box.min.z <= region.max.z && box.max.z >= region.min.z
end

areas_of = lambda do |definition, transformation, inherited|
  front = Hash.new(0.0)
  back = Hash.new(0.0)
  add = lambda do |entities, placed, material|
    entities.each do |entity|
      if entity.is_a?(Sketchup::Face)
        area = entity.area(placed) * square_metre
        front[material_name.call(entity.material || material)] += area
        back[material_name.call(entity.back_material || material)] += area
      elsif entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)
        add.call(entity.definition.entities, placed * entity.transformation, entity.material || material)
      end
    end
  end
  add.call(definition.entities, transformation, inherited)
  rounded = ->(table) { table.map { |name, area| [name, area.round(3)] }.sort_by { |_, area| -area }.to_h }
  { front_m2: rounded.call(front), back_m2: rounded.call(back) }
end

search = lambda do |root|
  found = []
  matched = 0
  walk = lambda do |entities, transformation, path, tags_above, depth, inherited|
    entities.each do |entity|
      next unless entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance)

      definition = entity.definition
      placed = transformation * entity.transformation
      name = kit.display_name(entity)
      definition_name = kit.decode_name(definition.name)
      box = world_box.call(definition, placed)
      own_materials = [entity.material ? entity.material.display_name : nil].compact + face_materials[definition]
      hit = (by_name.nil? || by_name =~ name) &&
            (by_definition.nil? || by_definition =~ definition_name || by_definition =~ definition.description.to_s) &&
            (by_tag.nil? || by_tag =~ entity.layer.name) &&
            (by_material.nil? || own_materials.any? { |material| by_material =~ material }) &&
            (region.nil? || overlaps.call(box))
      if hit
        matched += 1
        if found.size < limit
          item = {
            id: entity.persistent_id, path: path + [name], name: name, definition: definition_name,
            description: definition.description.to_s[0, 200], tag: entity.layer.name, tags_above: tags_above,
            box_mm: kit.box_mm(box),
            size_mm: box.empty? ? nil : [box.width, box.height, box.depth].map { |length| kit.millimetres(length) },
            world_scale: kit.world_scale(placed), instances: definition.count_instances,
            hidden: entity.hidden?, locked: entity.locked?,
            dictionaries: (entity.attribute_dictionaries || []).map(&:name),
            definition_dictionaries: (definition.attribute_dictionaries || []).map(&:name)
          }
          item.merge!(areas_of.call(definition, placed, entity.material || inherited)) if with_areas
          found << item
        end
      end
      next if depth >= depth_limit

      walk.call(definition.entities, placed, path + [name], tags_above + [entity.layer.name], depth + 1,
                entity.material || inherited)
    end
  end
  walk.call(root, Geom::Transformation.new, [], [], 1, nil)
  { count: matched, truncated: matched > found.size, objects: found }
end

result = { title: model.title }
if @args['file']
  file = @args['file']
  before = model.definitions.size
  result = { title: File.basename(file), file: file }.merge(kit.with_file(file) { |definition| search.call(definition.entities) })
  result[:definitions] = { before: before, after: model.definitions.size }
else
  result.merge!(search.call(model.entities))
end
result[:modified] = { before: modified, after: model.modified? }

if @args['out']
  kit.write_json(@args['out'], result).merge(count: result[:count], truncated: result[:truncated],
                                              modified: result[:modified])
else
  result
end
