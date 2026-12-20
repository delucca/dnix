# frozen_string_literal: true

# Casts rays through the model and reports what each meets: point, distance, tags, objects, normal and materials.
#
# Changes nothing, and never hides anything to see past it: it steps 0.05 mm beyond a hit and casts again. The reply's
# "modified" holds the flag before and after the call. Rays meet only what is visible, as SketchUp's raytest does with
# its visible-only flag on.
#
# A ray down from above a roof meets the roof first: start below it, or ask for "all". The first hit not on a tag in
# "skip_tags" is reported; with "all", every hit along the ray up to "max_hits". One call casts at most 20,000 rays.
#
# Per hit: the point and its distance from the origin in mm, the tags along the hit's path (Untagged left out), the
# names and persistent ids of the groups and components on the path, and when it is a face, its normal in world
# coordinates and its front and back materials.
#
# args: {
#   "from_mm" => [[500, 9300, 1200], [800, 9300, 1200]],   # ray origins in world mm; or one of:
#   "line" => { "from_mm" => [200, 4000, 6200], "to_mm" => [200, 13000, 6200], "step_mm" => 25 },
#   "grid" => { "min_mm" => [-100, 9800], "max_mm" => [900, 11800], "z_mm" => 2300, "step_mm" => 100 },
#   "direction" => [0, 0, 1],          # required: up is [0, 0, 1], down [0, 0, -1]
#   "skip_tags" => ["Lighting - Fixtures"],  # exact tag names to pass through, as model_info lists them
#   "all" => false,                    # true reports every hit along each ray
#   "max_hits" => 40,                  # most hits per ray with "all"
#   "out" => "C:/Projects/house/rays.json"   # optional: write the result there (a new file) and reply with counts
# }

load File.join(File.dirname(__FILE__), 'kit.rb')

kit = SUBridge::Kit
model = kit.model
modified = model.modified?
most_rays = 20_000
direction = Geom::Vector3d.new(*kit.fetch(@args, 'direction').map(&:to_f))
raise ArgumentError, '"direction" must not be zero' unless direction.valid?

direction.normalize!
skip = @args['skip_tags'] || []
every = @args['all'] ? true : false
most_hits = (@args['max_hits'] || 40).to_i
step_past = kit.inches(0.05)
kit.new_file(@args['out']) if @args['out']

steps = lambda do |length, step|
  raise ArgumentError, '"step_mm" must be positive' unless step.to_f.positive?

  count = (length / step.to_f).floor
  raise ArgumentError, "#{count + 1} rays along one axis; use a larger step_mm" if count + 1 > most_rays

  (0..count).map { |index| index * step.to_f }
end

origins =
  if @args['from_mm']
    @args['from_mm']
  elsif @args['line']
    line = @args['line']
    start = kit.fetch(line, 'from_mm').map(&:to_f)
    finish = kit.fetch(line, 'to_mm').map(&:to_f)
    delta = finish.zip(start).map { |a, b| a - b }
    length = Math.sqrt(delta.map { |value| value * value }.reduce(:+))
    steps.call(length, kit.fetch(line, 'step_mm')).map do |along|
      fraction = length.zero? ? 0.0 : along / length
      start.zip(delta).map { |value, change| value + change * fraction }
    end
  elsif @args['grid']
    grid = @args['grid']
    low = kit.fetch(grid, 'min_mm').map(&:to_f)
    high = kit.fetch(grid, 'max_mm').map(&:to_f)
    z = kit.fetch(grid, 'z_mm').to_f
    step = kit.fetch(grid, 'step_mm')
    steps.call(high[0] - low[0], step).product(steps.call(high[1] - low[1], step)).map do |dx, dy|
      [low[0] + dx, low[1] + dy, z]
    end
  else
    raise ArgumentError, 'give "from_mm", "line" or "grid"'
  end
raise ArgumentError, "#{origins.size} rays; most allowed is #{most_rays}" if origins.size > most_rays

untagged = model.layers[0]
round_vector = ->(vector) { vector.to_a.map { |value| value.round(4) } }

# Transforming a normal by the path's transformation is wrong under uneven scale; the inverse transpose is right.
world_normal = lambda do |face, path|
  transformation = path.inject(Geom::Transformation.new) do |product, entity|
    entity.respond_to?(:transformation) ? product * entity.transformation : product
  end
  inverse = transformation.inverse.to_a
  local = face.normal.to_a
  values = (0..2).map { |row| (0..2).reduce(0.0) { |sum, column| sum + inverse[row * 4 + column] * local[column] } }
  normal = Geom::Vector3d.new(*values)
  normal.normalize! if normal.valid?
  normal
end

hit_of = lambda do |origin, point, path|
  face = path.last
  containers = path.select { |entity| entity.is_a?(Sketchup::Group) || entity.is_a?(Sketchup::ComponentInstance) }
  hit = {
    point_mm: kit.point_mm(point),
    distance_mm: kit.millimetres(origin.distance(point)),
    tags: path.select { |entity| entity.respond_to?(:layer) && entity.layer != untagged }.map { |entity| entity.layer.name },
    objects: containers.map { |entity| { name: kit.display_name(entity), id: entity.persistent_id } }
  }
  if face.is_a?(Sketchup::Face)
    hit[:normal] = round_vector.call(world_normal.call(face, path[0..-2]))
    hit[:material] = face.material ? face.material.display_name : nil
    hit[:back_material] = face.back_material ? face.back_material.display_name : nil
  else
    hit[:entity] = face.typename
  end
  hit
end

rays = origins.map do |values|
  origin = kit.point3d(values)
  start = origin
  hits = []
  tries = 0
  while hits.size < (every ? most_hits : 1) && tries < most_hits * 4
    tries += 1
    found = model.raytest([start, direction], true)
    break unless found

    point, path = found
    skipped = path.any? { |entity| entity.respond_to?(:layer) && skip.include?(entity.layer.name) }
    hits << hit_of.call(origin, point, path) unless skipped
    start = point.offset(direction, step_past)
  end
  { from_mm: values, hits: hits }
end

result = { direction: round_vector.call(direction), count: rays.size, rays: rays,
           modified: { before: modified, after: model.modified? } }
if @args['out']
  kit.write_json(@args['out'], result).merge(count: rays.size, hits: rays.map { |ray| ray[:hits].size }.reduce(0, :+),
                                              modified: result[:modified])
else
  result
end
