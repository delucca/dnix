# frozen_string_literal: true

require 'json'

module SUBridge
  # Helpers the routines share. Each routine loads this file, so an edit takes effect on the next call.
  # A routine in use-layout or use-enscape loads it with:
  #   load File.join(File.dirname(__FILE__), '..', '..', '..', 'use-sketchup', 'scripts', 'ruby', 'kit.rb')
  module Kit
    # Routines load this file on every call; a second assignment would warn each time.
    MM_PER_INCH = 25.4 unless const_defined?(:MM_PER_INCH)

    module_function

    def inches(millimetres)
      millimetres.to_f / MM_PER_INCH
    end

    def millimetres(length)
      (length.to_f * MM_PER_INCH).round(1)
    end

    def point_mm(point)
      point.to_a.map { |value| millimetres(value) }
    end

    def box_mm(box)
      return nil if box.empty?

      { min: point_mm(box.min), max: point_mm(box.max) }
    end

    def point3d(values_mm)
      Geom::Point3d.new(*values_mm.map { |value| inches(value) })
    end

    def frame(values_mm)
      x, y, width, height = values_mm.map { |value| inches(value) }
      Geom::Bounds2d.new(x, y, width, height)
    end

    def frame_mm(bounds)
      corner = bounds.upper_left
      [corner.x, corner.y, bounds.width, bounds.height].map { |value| millimetres(value) }
    end

    def world_box(definition, transformation)
      box = Geom::BoundingBox.new
      local = definition.bounds
      8.times { |index| box.add(local.corner(index).transform(transformation)) } unless local.empty?
      box
    end

    def fetch(args, key)
      value = args[key]
      raise ArgumentError, "missing argument #{key.inspect}" if value.nil? || value == ''

      value
    end

    def model
      Sketchup.active_model || raise('no model is open in SketchUp')
    end

    def saved_model_path
      path = model.path
      raise 'save the model first: LayOut links to the file on disk' if path.empty?
      raise 'the model has unsaved changes: save it so the file on disk matches' if model.modified?

      path
    end

    def operation(name)
      active = model
      active.start_operation(name, true)
      result = yield active
      active.commit_operation
      result
    rescue Exception # rubocop:disable Lint/RescueException -- the model must not stay inside an open operation
      active.abort_operation if active
      raise
    end

    def new_file(path)
      raise "#{path} already exists: choose another name, an existing file is never replaced" if File.exist?(path)

      make_folder(File.dirname(path))
      path
    end

    def new_folder(path)
      if File.exist?(path)
        raise "#{path} is a file, not a folder" unless File.directory?(path)
        raise "#{path} already holds files: choose a new folder, files are never replaced" unless Dir.empty?(path)
      else
        make_folder(path)
      end
      path
    end

    def write_json(path, value)
      data = JSON.pretty_generate(value)
      File.open(new_file(path), File::WRONLY | File::CREAT | File::EXCL | File::BINARY) { |file| file.write(data) }
      { written: path, bytes: data.bytesize }
    end

    def expect_model(args)
      expected = args['expect_model']
      return nil if expected.nil?

      path = model.path
      wanted = comparable_path(expected)
      held = comparable_path(path)
      matches = !wanted.empty? && (held == wanted || held.end_with?("/#{wanted.sub(%r{\A/+}, '')}"))
      raise "the open model is #{path.empty? ? 'not saved yet' : path}, not #{expected}: nothing was done" unless matches

      path
    end

    def entity(id)
      found = model.find_entity_by_persistent_id(Integer(id))
      raise "no entity in the open model has persistent id #{id}" unless found

      found
    end

    def display_name(entity)
      name = entity.respond_to?(:name) ? entity.name.to_s : ''
      name = entity.definition.name.to_s if name.empty? && entity.respond_to?(:definition)
      decode_name(name)
    end

    # Downloaded components arrive named like "=_UTF-8_Q_Caf=C3=A9_table=2Eskp_=" or "Sliding+door+2+leaves".
    def decode_name(name)
      text = name.to_s.gsub(/=[?_]UTF-8[?_]Q[?_](.*)[?_]=/i) do
        bytes = Regexp.last_match(1).b.tr('_', ' ').gsub(/=(\h\h)/) { [Regexp.last_match(1)].pack('H2') }
        bytes.force_encoding(Encoding::UTF_8).scrub('?')
      end
      text = text.tr('+', ' ').strip
      text.empty? ? name.to_s : text
    end

    def world_transformation(entity)
      transformation = entity.respond_to?(:transformation) ? entity.transformation : Geom::Transformation.new
      owner = entity.parent
      while owner.is_a?(Sketchup::ComponentDefinition)
        instances = owner.instances
        unless instances.size == 1
          raise "#{display_name(entity)} sits inside #{decode_name(owner.name)}, which has #{instances.size} " \
                'instances: it has no single place in the model'
        end

        transformation = instances.first.transformation * transformation
        owner = instances.first.parent
      end
      transformation
    end

    # Transformation#xaxis is always a unit vector, so it cannot show scale.
    def world_scale(transformation)
      probe = inches(100)
      [X_AXIS, Y_AXIS, Z_AXIS].map do |axis|
        vector = Geom::Vector3d.new(axis.x * probe, axis.y * probe, axis.z * probe)
        (vector.transform(transformation).length.to_f / probe).round(4)
      end
    end

    def select_page(page)
      options = model.options['PageOptions']
      animated = options['ShowTransition']
      options['ShowTransition'] = false
      begin
        model.pages.selected_page = page
      ensure
        options['ShowTransition'] = animated
      end
      page
    end

    # A model cannot load itself. Operations do not nest: never call this inside Kit.operation.
    def with_file(path)
      raise "no .skp file at #{path}" unless File.file?(path)

      active = model
      open_path = active.path
      if !open_path.empty? && comparable_path(File.expand_path(path)) == comparable_path(File.expand_path(open_path))
        raise "#{path} is the open model: read it directly"
      end

      active.start_operation('Read another model', true)
      begin
        yield active.definitions.load(path)
      ensure
        active.abort_operation
      end
    end

    def comparable_path(path)
      path.to_s.tr('\\', '/').downcase
    end

    def make_folder(folder)
      return if File.directory?(folder)

      parent = File.dirname(folder)
      make_folder(parent) unless parent == folder
      Dir.mkdir(folder)
    end
  end
end
