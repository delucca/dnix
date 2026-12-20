# frozen_string_literal: true

# Copies an Enscape light the user placed to other fixtures or points, in one undoable operation; never saves.
# Each copy is an instance of the sample's own definition, so it shares every setting with the sample: nothing here
# writes Enscape's light data, and a light type exists only once the user has placed one. Copies go at the top level.
# args: {
#   "source" => 1234,              # persistent id of the light the user placed (enscape_info lists it)
#   "relative_to" => 2345,         # with "hosts": the fixture the sample sits in
#   "hosts" => [3456, 4567],       # each gets a copy in the sample's pose relative to "relative_to"
#   "at" => [[1200, 3400, 2450], { "point_mm" => [1800, 3400, 2450], "axes" => [[1, 0, 0], [0, 0, -1], [0, 1, 0]] }],
#                                  # instead of "hosts": world points in mm. "axes" (x, y, z, perpendicular, right-handed)
#                                  # turns the copy, and a linear light runs along its y axis; without axes the copy keeps
#                                  # the sample's turn
#   "tag" => "source",             # optional: "source" (default, the sample's tag), "host" (each host's tag), or the name
#                                  # of a tag that exists
#   "name" => "Light {n}",         # optional: the copies' name; "{n}" becomes the place's number, from 1 in the order given
#   "skip_lit" => true,            # optional, default true: a host whose box already holds a light gets no copy
#   "expect_model" => "house.skp"  # optional: do nothing unless the open model's path ends with this
# }

load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')
load File.join(File.dirname(__FILE__), 'enscape_kit.rb')

kit = SUBridge::Kit
enscape = SUBridge::EnscapeKit
model = kit.model
kit.expect_model(@args)

source = kit.entity(kit.fetch(@args, 'source'))
unless enscape.light?(source)
  raise "#{@args['source']} is #{kit.display_name(source)}, not an Enscape light: enscape_info lists the lights"
end

source_world = kit.world_transformation(source)
hosts = @args['hosts']
points = @args['at']
raise ArgumentError, 'give "hosts" with "relative_to", or "at", and not both' unless hosts.nil? ^ points.nil?

tag_choice = @args['tag'] || 'source'
named_tag = nil
if tag_choice == 'host'
  raise ArgumentError, '"tag": "host" needs "hosts"' unless hosts
elsif tag_choice != 'source'
  named_tag = model.layers[tag_choice]
  raise "no tag named #{tag_choice}: create it first, or keep the sample's tag and move the lights after" unless named_tag
end

vector = lambda do |values|
  unless values.is_a?(Array) && values.size == 3 && values.all? { |value| value.is_a?(Numeric) }
    raise ArgumentError, "an axis is three numbers, not #{values.inspect}"
  end

  Geom::Vector3d.new(*values.map(&:to_f))
end

targets =
  if hosts
    reference = kit.entity(kit.fetch(@args, 'relative_to'))
    relative = kit.world_transformation(reference).inverse * source_world
    hosts.map do |id|
      host = kit.entity(id)
      { host: host, world: kit.world_transformation(host) * relative }
    end
  else
    points.map do |item|
      spec = item.is_a?(Hash) ? item : { 'point_mm' => item }
      point = kit.point3d(kit.fetch(spec, 'point_mm'))
      if spec['axes']
        raise ArgumentError, 'give three axes: x, y and z' unless spec['axes'].is_a?(Array) && spec['axes'].size == 3

        x, y, z = spec['axes'].map { |values| vector.call(values) }
        perpendicular = [[x, y], [y, z], [z, x]].all? { |a, b| (a.dot(b) / (a.length * b.length)).abs < 1e-6 }
        right_handed = x.cross(y).dot(z) > 0
        raise ArgumentError, "the axes #{spec['axes'].inspect} are not perpendicular and right-handed" unless perpendicular && right_handed

        { world: Geom::Transformation.axes(point, x, y, z) }
      else
        { world: Geom::Transformation.translation(point - source_world.origin) * source_world }
      end
    end
  end

# A host is lit when a light's origin falls inside its world box.
world_box = lambda do |host|
  world = kit.world_transformation(host)
  bounds = host.definition.bounds
  corners = (0..7).map { |index| bounds.corner(index).transform(world) }
  [:x, :y, :z].map { |axis| corners.map { |corner| corner.send(axis).to_f }.minmax }
end
inside = lambda do |box, point|
  box.zip([point.x, point.y, point.z]).all? { |(low, high), value| value.to_f.between?(low, high) }
end
skip_lit = @args.fetch('skip_lit', true)
lit = []
if hosts && skip_lit
  enscape.light_definitions(model).each do |definition|
    definition.instances.each { |light| enscape.placements(light).each { |world, _| lit << world.origin } }
  end
end

pattern = @args['name']
placed = []
skipped = []
kit.operation('Copy Enscape light') do |active|
  targets.each_with_index do |target, index|
    host = target[:host]
    if host && skip_lit
      box = world_box.call(host)
      if lit.any? { |point| inside.call(box, point) }
        skipped << { host: host.persistent_id, name: kit.display_name(host), why: 'a light already sits inside its box' }
        next
      end
    end

    copy = active.entities.add_instance(source.definition, target[:world])
    copy.layer = if named_tag
                   named_tag
                 elsif tag_choice == 'host'
                   host.layer
                 else
                   source.layer
                 end
    copy.name = pattern.gsub('{n}', (index + 1).to_s) if pattern
    lit << copy.transformation.origin
    placed << { id: copy.persistent_id, name: copy.name, host: host && host.persistent_id,
                origin_mm: kit.point_mm(copy.transformation.origin), tag: copy.layer.name,
                scale: kit.world_scale(copy.transformation) }
  end
end

definition = kit.decode_name(source.definition.name)
count = source.definition.instances.size
{
  placed: placed,
  skipped: skipped,
  definition: definition,
  instances: count,
  shared: "The copies are instances of #{definition}, like the sample: they share its settings, so a change to one " \
          "in Enscape changes all #{count}. Make Unique on one in SketchUp gives it its own definition.",
  modified: model.modified?
}
