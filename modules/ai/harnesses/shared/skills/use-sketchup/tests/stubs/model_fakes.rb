# frozen_string_literal: true

# A model with scenes, tags, tag folders, a section plane, a camera and nested groups, for running screenshot, scenes
# and tags under plain Ruby. Selecting a scene applies its saved tags, folders, plane and camera, as SketchUp does.
# Loaded after sketchup.rb: ruby -I tests/stubs tests/bridge_harness.rb <main.rb> <stop> tests/stubs/model_fakes.rb

module Geom
  class Vector3d
    attr_reader :x, :y, :z

    def initialize(x = 0, y = 0, z = 0)
      @x = x.to_f
      @y = y.to_f
      @z = z.to_f
    end

    def to_a
      [x, y, z]
    end
  end

  class Point3d < Vector3d
    def transform(offset)
      Point3d.new(x + offset.x, y + offset.y, z + offset.z)
    end
  end

  class BoundingBox
    attr_reader :points

    def initialize
      @points = []
    end

    def add(point)
      @points << point
    end

    def empty?
      @points.empty?
    end
  end

  class FakeBounds
    def initialize(corners)
      @corners = corners
    end

    def empty?
      @corners.empty?
    end

    def corner(index)
      Point3d.new(*@corners.fetch(index))
    end
  end
end

X_AXIS = Geom::Vector3d.new(1, 0, 0) unless defined?(X_AXIS)
Y_AXIS = Geom::Vector3d.new(0, 1, 0) unless defined?(Y_AXIS)
Z_AXIS = Geom::Vector3d.new(0, 0, 1) unless defined?(Z_AXIS)
PAGE_USE_CAMERA = 1 unless defined?(PAGE_USE_CAMERA)
PAGE_USE_RENDERING_OPTIONS = 2 unless defined?(PAGE_USE_RENDERING_OPTIONS)
PAGE_USE_SECTION_PLANES = 16 unless defined?(PAGE_USE_SECTION_PLANES)
PAGE_USE_LAYER_VISIBILITY = 32 unless defined?(PAGE_USE_LAYER_VISIBILITY)
PAGE_USE_HIDDEN = 128 unless defined?(PAGE_USE_HIDDEN)

module Sketchup
  class Camera
    attr_accessor :eye, :target, :up, :fov, :height

    def initialize(eye, target, up, perspective = true, fov = 35)
      @eye = eye
      @target = target
      @up = up
      @perspective = perspective
      @fov = fov
      @height = 100
    end

    def perspective?
      @perspective
    end
  end

  class FakeView
    attr_reader :camera

    def initialize
      @camera = Camera.new([0, 0, 0], [1, 0, 0], [0, 0, 1])
    end

    def camera=(camera)
      @camera = camera
    end

    def vpwidth
      1600
    end

    def vpheight
      1000
    end

    def zoom_extents
      self
    end

    def write_image(options)
      page = Sketchup.active_model.pages.selected_page
      File.binwrite(options[:filename], "#{page ? page.name : '-'} #{@camera.eye.inspect}")
      true
    end
  end

  class FakeFolder
    attr_reader :name, :folders

    def initialize(name)
      @name = name
      @visible = true
      @folders = []
    end

    def visible?
      @visible
    end

    def visible=(value)
      @visible = value
    end
  end

  class FakeTag
    attr_reader :name
    attr_accessor :folder

    def initialize(name, folder = nil)
      @name = name
      @folder = folder
      @visible = true
    end

    def visible?
      @visible
    end

    def visible=(value)
      @visible = value
    end
  end

  class FakeLayers
    include Enumerable
    attr_reader :folders

    def initialize(tags, folders)
      @tags = tags
      @folders = folders
    end

    def each(&block)
      @tags.each(&block)
    end

    def [](key)
      key.is_a?(Integer) ? @tags[key] : @tags.find { |tag| tag.name == key }
    end

    def add(name)
      tag = FakeTag.new(name)
      @tags << tag
      tag
    end

    def add_folder(name)
      folder = FakeFolder.new(name)
      @folders << folder
      folder
    end
  end

  class FakeScene
    attr_accessor :name, :description, :hidden, :hidden_folders, :plane, :camera, :use_style

    def initialize(name, hidden, hidden_folders, plane, camera)
      @name = name
      @hidden = hidden
      @hidden_folders = hidden_folders
      @plane = plane
      @camera = camera
    end

    def layers
      hidden
    end

    def layer_folders
      hidden_folders
    end

    def use_hidden_layers?
      true
    end

    def update(_flags = nil)
      true
    end

    def set_visibility(tag, visible)
      visible ? hidden.delete(tag) : (hidden << tag unless hidden.include?(tag))
    end
  end

  class FakeScenes
    include Enumerable
    attr_reader :selected_page

    def initialize(model)
      @model = model
      @scenes = []
    end

    def each(&block)
      @scenes.each(&block)
    end

    def size
      @scenes.size
    end

    def selected_page=(scene)
      @model.operations << [:select, scene.name]
      @selected_page = scene
      @model.layers.each { |tag| tag.visible = !scene.hidden.include?(tag) }
      @model.layers.folders.each { |folder| folder.visible = !scene.hidden_folders.include?(folder) }
      @model.entities.active_section_plane = scene.plane
      @model.active_view.camera = scene.camera
    end

    def add(name, _flags = nil)
      hidden = @model.layers.reject(&:visible?)
      folders = @model.layers.folders.reject(&:visible?)
      scene = FakeScene.new(name, hidden, folders, @model.entities.active_section_plane, @model.active_view.camera)
      @scenes << scene
      scene
    end

    def clear
      @scenes = []
      @selected_page = nil
    end
  end

  class FakeEntities
    attr_accessor :active_section_plane
  end

  class FakePlane
    attr_reader :name

    def initialize(name)
      @name = name
    end
  end

  class FakeDefinition
    attr_reader :name, :instances

    def initialize(name)
      @name = name
      @instances = []
    end
  end

  class ComponentDefinition < FakeDefinition; end

  class Group
    attr_accessor :layer, :parent
    attr_reader :persistent_id

    def initialize(id, parent, layer)
      @persistent_id = id
      @parent = parent
      @layer = layer
    end

    def typename
      'Group'
    end
  end

  class ComponentInstance < Group; end

  class FakeModel
    attr_reader :active_layer

    def active_layer=(tag)
      operations << [:active_tag, tag.name]
      @active_layer = tag
    end

    def pages
      @scenes ||= FakeScenes.new(self)
    end

    def layers
      @layers ||= FakeLayers.new([FakeTag.new('Layer0')], [])
    end

    def entities
      @entities ||= FakeEntities.new
    end

    def active_view
      @active_view ||= FakeView.new
    end

    def options
      @options ||= { 'PageOptions' => { 'ShowTransition' => true } }
    end

    def find_entity_by_persistent_id(id)
      (@by_id || {})[id]
    end

    # Scenes Plan (hides Furniture, cuts with P1) and Iso (hides nothing, no cut), tags Walls, Furniture, Doors and
    # Lights in folder Lighting, and a group three levels deep under a component that has three copies. Plan is
    # selected and the tag named "active" is active. With "by_hand", the user then hides Walls and the Lighting
    # folder, turns the cut off and moves the camera; without it, only the camera moves.
    def reset_scenes!(active = 'Layer0', by_hand = true)
      folder = FakeFolder.new('Lighting')
      walls = FakeTag.new('Walls')
      furniture = FakeTag.new('Furniture')
      lights = FakeTag.new('Lights', folder)
      @layers = FakeLayers.new([FakeTag.new('Layer0'), walls, furniture, FakeTag.new('Doors'), lights], [folder])
      @entities = FakeEntities.new
      @active_view = FakeView.new
      @active_layer = @layers[active]
      @operations = []
      pages.clear
      plane = FakePlane.new('P1')
      plan = FakeScene.new('Plan', [furniture], [], plane, Camera.new([0, 0, 9], [0, 0, 0], [0, 1, 0], false))
      iso = FakeScene.new('Iso', [], [], nil, Camera.new([5, -5, 5], [0, 0, 0], [0, 0, 1]))
      pages.instance_variable_set(:@scenes, [plan, iso])
      pages.selected_page = plan
      if by_hand
        walls.visible = false
        folder.visible = false
        @entities.active_section_plane = nil
      end
      @active_view.camera = Camera.new([9, 9, 9], [0, 0, 0], [0, 0, 1])
      @operations = []

      copied = ComponentDefinition.new('Cabinet')
      3.times { |index| copied.instances << ComponentInstance.new(100 + index, self, @layers[0]) }
      middle = ComponentDefinition.new('Drawer')
      middle.instances << Group.new(200, copied, @layers[0])
      single = ComponentDefinition.new('Lamp')
      single.instances << Group.new(300, self, @layers[0])
      @by_id = { 201 => Group.new(201, middle, @layers[0]), 301 => Group.new(301, single, @layers[0]) }
      true
    end

    # What the tests compare after a call.
    def view_state
      {
        'selected' => pages.selected_page && pages.selected_page.name,
        'visible' => layers.map { |tag| [tag.name, tag.visible?] }.to_h,
        'folders' => layers.folders.map { |folder| [folder.name, folder.visible?] }.to_h,
        'plane' => entities.active_section_plane && entities.active_section_plane.name,
        'eye' => active_view.camera.eye,
        'active_tag' => active_layer && active_layer.name,
        'operations' => operations.map { |entry| entry.map(&:to_s) },
        'tags_of' => (@by_id || {}).map { |id, entity| [id.to_s, entity.layer.name] }.to_h
      }
    end
  end
end
