# frozen_string_literal: true

# What the Enscape routines touch, over use-sketchup's stubs: geometry, definitions, instances, materials, tags,
# scenes and attribute dictionaries. Lengths are inches, as in SketchUp. load_enscape_fixture builds a small model.

module Geom
  class Vector3d
    attr_reader :x, :y, :z

    def initialize(x = 0.0, y = 0.0, z = 0.0)
      @x = x.to_f
      @y = y.to_f
      @z = z.to_f
    end

    def to_a
      [x, y, z]
    end

    def length
      Math.sqrt(dot(self))
    end

    def dot(other)
      (x * other.x) + (y * other.y) + (z * other.z)
    end

    def cross(other)
      Vector3d.new((y * other.z) - (z * other.y), (z * other.x) - (x * other.z), (x * other.y) - (y * other.x))
    end

    def normalize
      size = length
      Vector3d.new(x / size, y / size, z / size)
    end

    def transform(transformation)
      transformation.apply_vector(self)
    end
  end

  class Point3d < Vector3d
    def -(other)
      Vector3d.new(x - other.x, y - other.y, z - other.z)
    end

    def transform(transformation)
      transformation * self
    end
  end

  # An affine map: the 3x3 matrix's columns are the images of the axes; then a translation.
  class Transformation
    attr_reader :columns, :translation

    def initialize(columns = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], translation = [0.0, 0.0, 0.0])
      @columns = columns.map { |column| column.map(&:to_f) }
      @translation = translation.map(&:to_f)
    end

    def self.axes(origin, xaxis, yaxis, zaxis)
      new([xaxis.to_a, yaxis.to_a, zaxis.to_a], origin.to_a)
    end

    def self.translation(vector)
      new([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]], vector.to_a)
    end

    def linear(values)
      (0..2).map { |row| (0..2).sum { |column| columns[column][row] * values[column] } }
    end

    def apply_vector(vector)
      Vector3d.new(*linear(vector.to_a))
    end

    def *(other)
      if other.is_a?(Transformation)
        Transformation.new(other.columns.map { |column| linear(column) },
                           linear(other.translation).zip(translation).map { |a, b| a + b })
      else
        Point3d.new(*linear(other.to_a).zip(translation).map { |a, b| a + b })
      end
    end

    def inverse
      a, b, c = columns
      det = Vector3d.new(*a).dot(Vector3d.new(*b).cross(Vector3d.new(*c)))
      rows = [Vector3d.new(*b).cross(Vector3d.new(*c)), Vector3d.new(*c).cross(Vector3d.new(*a)),
              Vector3d.new(*a).cross(Vector3d.new(*b))].map { |row| row.to_a.map { |value| value / det } }
      inverted = (0..2).map { |column| rows.map { |row| row[column] } }
      result = Transformation.new(inverted)
      Transformation.new(inverted, result.linear(translation).map { |value| -value })
    end

    def origin
      Point3d.new(*translation)
    end

    def xaxis
      Vector3d.new(*columns[0]).normalize
    end

    def yaxis
      Vector3d.new(*columns[1]).normalize
    end

    def zaxis
      Vector3d.new(*columns[2]).normalize
    end
  end

  class BoundingBox
    attr_reader :min, :max

    def initialize(min, max)
      @min = min
      @max = max
    end

    def corner(index)
      Point3d.new(index & 1 == 1 ? max.x : min.x, index & 2 == 2 ? max.y : min.y, index & 4 == 4 ? max.z : min.z)
    end

    def width
      max.x - min.x
    end

    def height
      max.y - min.y
    end

    def depth
      max.z - min.z
    end
  end
end

X_AXIS = Geom::Vector3d.new(1, 0, 0) unless defined?(X_AXIS)
Y_AXIS = Geom::Vector3d.new(0, 1, 0) unless defined?(Y_AXIS)
Z_AXIS = Geom::Vector3d.new(0, 0, 1) unless defined?(Z_AXIS)

module Sketchup
  class AttributeDictionary
    attr_reader :name, :values

    def initialize(name)
      @name = name
      @values = {}
    end

    def keys
      values.keys
    end

    def [](key)
      values[key]
    end
  end

  class Entity
    attr_accessor :name, :layer, :parent, :hidden
    attr_reader :persistent_id

    def initialize(name = '')
      @name = name
      @persistent_id = Sketchup.active_model.register(self)
      @dictionaries = []
      @hidden = false
    end

    def hidden?
      @hidden
    end

    def attribute_dictionaries
      @dictionaries.empty? ? nil : @dictionaries
    end

    def attribute_dictionary(name)
      @dictionaries.find { |dictionary| dictionary.name == name }
    end

    def get_attribute(dictionary, key, default = nil)
      found = attribute_dictionary(dictionary)
      found && found.values.key?(key) ? found[key] : default
    end

    def set_attribute(dictionary, key, value)
      found = attribute_dictionary(dictionary)
      unless found
        found = AttributeDictionary.new(dictionary)
        @dictionaries << found
      end
      Sketchup.active_model.modified = true
      found.values[key] = value
    end
  end

  class Named < Array
    def [](key)
      key.is_a?(String) ? find { |item| item.name == key } : super
    end
  end

  class Entities < Array
    def initialize(owner)
      super()
      @owner = owner
    end

    def add_instance(definition, transformation)
      instance = ComponentInstance.new(definition, transformation)
      instance.parent = @owner
      instance.layer = Sketchup.active_model.layers['Layer0']
      definition.instances << instance
      Sketchup.active_model.modified = true
      self << instance
      instance
    end
  end

  class ComponentDefinition < Entity
    attr_reader :entities, :instances, :bounds

    def initialize(name, min_mm, max_mm)
      super(name)
      @entities = Entities.new(self)
      @instances = []
      @bounds = Geom::BoundingBox.new(Geom::Point3d.new(*min_mm.map { |value| value / 25.4 }),
                                      Geom::Point3d.new(*max_mm.map { |value| value / 25.4 }))
    end
  end

  class ComponentInstance < Entity
    attr_reader :definition, :transformation

    def initialize(definition, transformation)
      super('')
      @definition = definition
      @transformation = transformation
    end
  end

  class Material < Entity; end

  class LayerFolder
    attr_reader :name, :folder

    def initialize(name, folder = nil)
      @name = name
      @folder = folder
    end
  end

  class Layer
    attr_reader :name, :folder

    def initialize(name, folder = nil, visible = true)
      @name = name
      @folder = folder
      @visible = visible
    end

    def visible?
      @visible
    end
  end

  class Page
    attr_reader :name, :layers, :layer_folders

    def initialize(name, saves_tags, hidden_tags = [], hidden_folders = [])
      @name = name
      @saves_tags = saves_tags
      @layers = hidden_tags
      @layer_folders = hidden_folders
    end

    def use_hidden_layers?
      @saves_tags
    end
  end

  FakeExtension = Struct.new(:name, :version, :loaded) do
    def loaded?
      loaded
    end
  end

  class FakeModel
    attr_reader :materials, :definitions, :entities, :layers

    def register(entity)
      @registry ||= {}
      @next_id = (@next_id || 1000) + 1
      @registry[@next_id] = entity
      @next_id
    end

    def find_entity_by_persistent_id(id)
      (@registry || {})[id]
    end

    def pages
      @pages || FakePages.new
    end

    def attribute_dictionaries
      @dictionaries
    end

    def mm(*values)
      values.map { |value| value / 25.4 }
    end

    def at_mm(x, y, z, turned = false)
      axes = turned ? [[0, 1, 0], [-1, 0, 0], [0, 0, 1]] : [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
      Geom::Transformation.new(axes, mm(x, y, z))
    end

    # Pendants 1 to 4 on a row, numbers 1 and 3 turned a quarter about z; the sample point light sits 30 mm along
    # pendant 1's own x axis and 216 mm above its origin, and another light already sits in pendant 4. Two instances of a sconce each hold the one
    # linear light of the sconce's definition. Materials: one sound, one cut short as a plugin once wrote it, one
    # with another root, one without Enscape data. Returns the ids the tests need.
    def load_enscape_fixture
      @registry = {}
      @modified = false
      @operations = []
      @dictionaries = nil
      @definitions = Named.new
      @materials = Named.new
      @entities = Entities.new(self)
      lighting = LayerFolder.new('Lighting')
      @layers = Named.new([Layer.new('Layer0'), Layer.new('Lights', lighting), Layer.new('Pendants'),
                           Layer.new('Spare', nil, false)])
      @pages = [Page.new('Living Iso', true), Page.new('Plan Lights Off', true, [@layers['Lights']]),
                Page.new('Plan Folder Off', true, [], [lighting]), Page.new('Free', false)]

      point = ComponentDefinition.new('Enscape.PointLight', [-95, -95, -95], [95, 95, 95])
      point.set_attribute('Enscape.Light', 'LightData',
                          '<?xml version="1.0" encoding="utf-8"?><SketchupLight xmlns:xsi="http://www.w3.org/2001/' \
                          'XMLSchema-instance" xsi:type="SketchupPointLight"><Luminosity>163.5</Luminosity>' \
                          '<LightSourceRadius>0.08</LightSourceRadius></SketchupLight>')
      linear = ComponentDefinition.new('Enscape.LinearLight', [-25.4, -30.7, -25.4], [25.4, 30.7, 25.4])
      linear.set_attribute('Enscape.Light', 'LightData',
                           '<?xml version="1.0" encoding="utf-8"?><SketchupLight xmlns:xsi="http://www.w3.org/2001/' \
                           'XMLSchema-instance" xsi:type="SketchupLinearLight"><Luminosity>80</Luminosity>' \
                           '<Length>0.06</Length></SketchupLight>')
      pendant = ComponentDefinition.new('Pendant', [-80, -80, 0], [80, 80, 400])
      pendant.set_attribute('Enscape.Material', 'MaterialData', 'left by an old survey')
      sconce = ComponentDefinition.new('Sconce', [-60, -60, 0], [60, 60, 200])
      @definitions.concat([point, linear, pendant, sconce])

      ids = {}
      [[1000, true], [2000, false], [3000, true], [4000, false]].each_with_index do |(x, turned), index|
        host = @entities.add_instance(pendant, at_mm(x, 2000, 2300, turned))
        host.layer = @layers['Pendants']
        host.name = "Pendant #{index + 1}"
        ids["pendant#{index + 1}"] = host.persistent_id
      end
      sample = @entities.add_instance(point, at_mm(1000, 2030, 2516))
      sample.layer = @layers['Lights']
      sample.name = 'Sample light'
      sample.set_attribute('Enscape.Instance', 'Seen', true)
      ids['sample'] = sample.persistent_id
      ids['lit'] = @entities.add_instance(point, at_mm(4000, 2000, 2400)).persistent_id

      upright = sconce.entities.add_instance(linear, Geom::Transformation.axes(Geom::Point3d.new(*mm(0, 0, 100)),
                                                                               X_AXIS, Geom::Vector3d.new(0, 0, -1), Y_AXIS))
      upright.layer = @layers['Lights']
      ids['nested'] = upright.persistent_id
      [5000, 6000].each_with_index do |x, index|
        holder = @entities.add_instance(sconce, at_mm(x, 0, 1800))
        holder.name = "Sconce #{index + 1}"
        ids["sconce#{index + 1}"] = holder.persistent_id
      end

      bom = "\uFEFF"
      sound = "#{bom}<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<SketchupMaterial xmlns:xsd=\"http://www.w3.org/2001/" \
              "XMLSchema\" xmlns:xsi=\"http://www.w3.org/2001/XMLSchema-instance\" Version=\"4\">\n  <Type>GENERIC</Type>\n" \
              "  <Roughness>0.9</Roughness>\n  <DiffuseTexture>\n    <Source>SKETCHUP</Source>\n" \
              "    <Filepath>C:/Projects/house/textures/oak.jpg</Filepath>\n  </DiffuseTexture>\n</SketchupMaterial>"
      cut = "#{bom}<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<SketchupMaterial xmlns:xsd=\"htt" \
            "C:/Projects/house/textures/stone.jpg</Filepath>\n  </DiffuseTexture>\n</SketchupMaterial>"
      { 'Oak' => sound, 'Stone' => cut, 'Odd' => '<SketchupLight/>', 'Paint' => nil }.each do |name, data|
        material = Material.new(name)
        material.set_attribute('Enscape.Material', 'MaterialData', data) if data
        @materials << material
      end

      @modified = false
      ids
    end
  end

  def self.extensions
    [FakeExtension.new('Enscape For SketchUp', '4.21.0.1088', true), FakeExtension.new('Sandbox Tools', '2.0', true)]
  end
end
