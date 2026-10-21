function result = pap_slam2_viewer(inputPath, varargin)
%PAP_SLAM2_VIEWER Visualiza y analiza un paquete SLAM 2 del JetAuto PAP.
%
%   R = pap_slam2_viewer()
%   R = pap_slam2_viewer("mapa_YYYYMMDDTHHMMSSZ.zip")
%   R = pap_slam2_viewer("carpeta_extraida", "Export", true)
%
% Sin argumentos, busca el mapa en la misma carpeta de este archivo. Esto
% permite extraer el ZIP y pulsar Run directamente en el editor de MATLAB.
%
% Abre el mapa de ocupacion, la trayectoria, la cobertura RGB-D, las
% detecciones de objetos y la nube PLY 3D. No requiere ROS. La lectura PLY
% incluida soporta el formato binario little-endian XYZ generado por el robot.
%
% Opciones:
%   "Export"    true/false (predeterminado true)
%   "MaxPoints" maximo de puntos 3D dibujados (predeterminado 180000)

% Equipo 3 PAP - HiWonder JetAuto / Jetson Orin Nano

    arguments
        inputPath {mustBeTextScalar} = ""
    end
    arguments (Repeating)
        varargin
    end

    options = parseOptions(varargin{:});
    if strlength(string(inputPath)) == 0
        inputPath = fileparts(mfilename("fullpath"));
    end
    inputPath = char(inputPath);
    [folder, cleanupObject] = prepareInput(inputPath); %#ok<ASGLU>

    yamlFile = firstFile(folder, "*.yaml", true);
    config = readMapYaml(yamlFile);
    pgmFile = fullfile(folder, config.image);
    if ~isfile(pgmFile)
        pgmFile = firstFile(folder, "*.pgm", true);
    end
    pgm = imread(pgmFile);
    if ndims(pgm) == 3
        pgm = rgb2gray(pgm);
    end
    gridImage = flipud(double(pgm)); % fila 1 = y minimo del mapa
    [height, width] = size(gridImage);
    [worldX, worldY] = gridWorldCoordinates(width, height, config.resolution, config.origin);
    mapRgb = occupancyRgb(gridImage);

    trajectory = readOptionalTable(folder, "*_recorrido.csv");
    coverage = readOptionalTable(folder, "*_cobertura_camara.csv");
    detections = readOptionalTable(folder, "*_detecciones.csv");
    metadata = readOptionalJson(folder, "*_slam2.json");
    heat = buildCameraHeatmap(gridImage, config, coverage);

    fig = figure("Name", "PAP SLAM 2 - Analisis MATLAB", ...
        "Color", "white", "Position", [80 60 1500 880]);
    layout = tiledlayout(fig, 2, 2, "TileSpacing", "compact", "Padding", "compact");
    title(layout, "PAP Equipo 3 - SLAM 2, trayectoria, vision RGB-D y mapa 3D", ...
        "FontWeight", "bold");

    axMap = nexttile(layout, 1);
    drawMap(axMap, worldX, worldY, mapRgb);
    hold(axMap, "on");
    drawTrajectory(axMap, trajectory);
    drawDetections(axMap, detections, true);
    title(axMap, "Mapa de ocupacion y trayectoria");
    xlabel(axMap, "X [m]"); ylabel(axMap, "Y [m]");

    axHeat = nexttile(layout, 2);
    drawMap(axHeat, worldX, worldY, mapRgb);
    hold(axHeat, "on");
    drawHeatmap(axHeat, worldX, worldY, heat);
    drawTrajectory(axHeat, trajectory);
    drawDetections(axHeat, detections, true);
    title(axHeat, "Cobertura de camara y objetos identificados");
    xlabel(axHeat, "X [m]"); ylabel(axHeat, "Y [m]");

    axCloud = nexttile(layout, 3);
    plyFile = firstFile(folder, "*_3d.ply", false);
    pointCount = 0;
    if ~isempty(plyFile)
        xyz = readPlyXyz(plyFile);
        pointCount = size(xyz, 1);
        if pointCount > options.MaxPoints
            indices = round(linspace(1, pointCount, options.MaxPoints));
            shown = xyz(indices, :);
        else
            shown = xyz;
        end
        scatter3(axCloud, shown(:,1), shown(:,2), shown(:,3), 3, shown(:,3), ".");
        axis(axCloud, "equal"); grid(axCloud, "on"); view(axCloud, 42, 28);
        xlabel(axCloud, "X [m]"); ylabel(axCloud, "Y [m]"); zlabel(axCloud, "Z [m]");
        title(axCloud, sprintf("Nube RGB-D 3D (%s puntos)", formatInteger(pointCount)));
        colorbar(axCloud); colormap(axCloud, turboOrParula(256));
    else
        axis(axCloud, "off");
        text(axCloud, 0.5, 0.5, "El paquete no contiene una nube PLY", ...
            "HorizontalAlignment", "center", "Units", "normalized");
    end

    axInfo = nexttile(layout, 4);
    axis(axInfo, "off");
    metrics = calculateMetrics(gridImage, config, trajectory, coverage, detections, pointCount);
    drawSummary(axInfo, metrics, metadata);

    if options.Export
        [baseFolder, baseName] = outputLocation(inputPath, folder, yamlFile);
        exportPath = fullfile(baseFolder, baseName + "_analisis_matlab.png");
        exportgraphics(fig, exportPath, "Resolution", 180);
    else
        exportPath = "";
    end

    result = struct(...
        "figure", fig, ...
        "exportPath", char(exportPath), ...
        "map", metrics, ...
        "trajectory", trajectory, ...
        "coverage", coverage, ...
        "detections", detections, ...
        "pointCount3D", pointCount);
end


function options = parseOptions(varargin)
    parser = inputParser;
    addParameter(parser, "Export", true, @(x)islogical(x) || isnumeric(x));
    addParameter(parser, "MaxPoints", 180000, @(x)isnumeric(x) && isscalar(x) && x > 0);
    parse(parser, varargin{:});
    options = parser.Results;
    options.Export = logical(options.Export);
    options.MaxPoints = round(options.MaxPoints);
end


function [folder, cleanupObject] = prepareInput(inputPath)
    cleanupObject = [];
    if isfolder(inputPath)
        folder = inputPath;
        return
    end
    if ~isfile(inputPath)
        error("PAP:InputNotFound", "No existe: %s", inputPath);
    end
    [~,~,extension] = fileparts(inputPath);
    if ~strcmpi(extension, ".zip")
        error("PAP:InputFormat", "La entrada debe ser un ZIP o una carpeta extraida.");
    end
    folder = tempname;
    mkdir(folder);
    unzip(inputPath, folder);
    cleanupObject = onCleanup(@()safeRemove(folder));
end


function safeRemove(folder)
    if isfolder(folder)
        rmdir(folder, "s");
    end
end


function path = firstFile(folder, pattern, required)
    files = dir(fullfile(folder, pattern));
    if isempty(files)
        if required
            error("PAP:MissingFile", "No se encontro %s en %s", pattern, folder);
        end
        path = '';
        return
    end
    path = fullfile(files(1).folder, files(1).name);
end


function config = readMapYaml(path)
    text = fileread(path);
    imageToken = regexp(text, '(?m)^image:\s*([^\r\n]+)', 'tokens', 'once');
    resolutionToken = regexp(text, '(?m)^resolution:\s*([-+0-9.eE]+)', 'tokens', 'once');
    originToken = regexp(text, '(?m)^origin:\s*\[([^\]]+)\]', 'tokens', 'once');
    if isempty(imageToken) || isempty(resolutionToken) || isempty(originToken)
        error("PAP:Yaml", "El YAML no contiene image, resolution u origin.");
    end
    config.image = strtrim(strrep(imageToken{1}, '"', ''));
    config.resolution = str2double(resolutionToken{1});
    config.origin = sscanf(originToken{1}, '%f,%f,%f').';
    if numel(config.origin) ~= 3
        config.origin = sscanf(strrep(originToken{1}, ',', ' '), '%f').';
    end
end


function tableData = readOptionalTable(folder, pattern)
    path = firstFile(folder, pattern, false);
    if isempty(path)
        tableData = table();
    else
        tableData = readtable(path, "VariableNamingRule", "preserve");
    end
end


function data = readOptionalJson(folder, pattern)
    path = firstFile(folder, pattern, false);
    if isempty(path)
        data = struct();
    else
        data = jsondecode(fileread(path));
    end
end


function [worldX, worldY] = gridWorldCoordinates(width, height, resolution, origin)
    [localX, localY] = meshgrid(((0:width-1) + 0.5) * resolution, ...
        ((0:height-1) + 0.5) * resolution);
    c = cos(origin(3)); s = sin(origin(3));
    worldX = origin(1) + c .* localX - s .* localY;
    worldY = origin(2) + s .* localX + c .* localY;
end


function rgb = occupancyRgb(gridImage)
    rgb = zeros([size(gridImage), 3]);
    occupied = gridImage < 65;
    unknown = gridImage >= 180 & gridImage <= 225;
    free = ~(occupied | unknown);
    for channel = 1:3
        layer = zeros(size(gridImage));
        layer(free) = 1.0;
        layer(unknown) = 0.72;
        layer(occupied) = 0.05;
        rgb(:,:,channel) = layer;
    end
end


function drawMap(ax, worldX, worldY, rgb)
    surface(ax, worldX, worldY, zeros(size(worldX)), rgb, ...
        "FaceColor", "texturemap", "EdgeColor", "none");
    view(ax, 2); axis(ax, "equal"); axis(ax, "tight"); grid(ax, "on");
    set(ax, "YDir", "normal", "Layer", "top");
end


function drawTrajectory(ax, trajectory)
    if isempty(trajectory) || ~all(ismember({'x_m','y_m'}, trajectory.Properties.VariableNames))
        return
    end
    plot(ax, trajectory.x_m, trajectory.y_m, "b-", "LineWidth", 2.0, ...
        "DisplayName", "Trayectoria");
    scatter(ax, trajectory.x_m, trajectory.y_m, 13, "b", "filled", ...
        "HandleVisibility", "off");
    scatter(ax, trajectory.x_m(end), trajectory.y_m(end), 55, [0.1 0.7 0.2], ...
        "filled", "DisplayName", "Posicion final");
end


function drawDetections(ax, detections, showLabels)
    required = {'world_x_m','world_y_m'};
    if isempty(detections) || ~all(ismember(required, detections.Properties.VariableNames))
        return
    end
    x = detections.world_x_m; y = detections.world_y_m;
    valid = isfinite(x) & isfinite(y);
    scatter(ax, x(valid), y(valid), 50, [0.15 0.75 0.2], "filled", ...
        "MarkerEdgeColor", "k", "DisplayName", "Objetos");
    if showLabels && ismember('class', detections.Properties.VariableNames)
        labels = string(detections.class);
        for index = find(valid).'
            text(ax, x(index) + 0.06, y(index) + 0.06, labels(index), ...
                "FontSize", 8, "Color", [0.05 0.35 0.05], "Interpreter", "none");
        end
    end
end


function heat = buildCameraHeatmap(gridImage, config, coverage)
    heat = zeros(size(gridImage));
    required = {'x_m','y_m','yaw_deg','range_m','hfov_deg'};
    if isempty(coverage) || ~all(ismember(required, coverage.Properties.VariableNames))
        return
    end
    step = max(config.resolution, 0.05);
    for sampleIndex = 1:height(coverage)
        yaw = deg2rad(coverage.yaw_deg(sampleIndex));
        halfFov = 0.5 * deg2rad(coverage.hfov_deg(sampleIndex));
        range = min(5.0, max(0.25, coverage.range_m(sampleIndex)));
        rayOffsets = linspace(-halfFov, halfFov, max(9, round(rad2deg(2*halfFov)/5)+1));
        for offset = rayOffsets
            angle = yaw + offset;
            for distance = 0.10:step:range
                x = coverage.x_m(sampleIndex) + distance*cos(angle);
                y = coverage.y_m(sampleIndex) + distance*sin(angle);
                [gx, gy] = worldToGrid(x, y, config);
                if gx < 1 || gx > size(gridImage,2) || gy < 1 || gy > size(gridImage,1)
                    break
                end
                if gridImage(gy,gx) < 65
                    break
                end
                heat(gy,gx) = heat(gy,gx) + 1;
            end
        end
    end
    sigma = max(1.0, 0.18/config.resolution);
    radius = ceil(3*sigma);
    [kx,ky] = meshgrid(-radius:radius, -radius:radius);
    kernel = exp(-(kx.^2 + ky.^2)/(2*sigma^2));
    kernel = kernel/sum(kernel, "all");
    heat = conv2(heat, kernel, "same");
    positive = sort(heat(heat > 0));
    if ~isempty(positive)
        upper = positive(max(1, round(0.97*numel(positive))));
        heat = min(1, heat/max(upper, eps));
    end
end


function [gx, gy] = worldToGrid(x, y, config)
    dx = x - config.origin(1); dy = y - config.origin(2);
    c = cos(config.origin(3)); s = sin(config.origin(3));
    localX = c*dx + s*dy;
    localY = -s*dx + c*dy;
    gx = floor(localX/config.resolution) + 1;
    gy = floor(localY/config.resolution) + 1;
end


function drawHeatmap(ax, worldX, worldY, heat)
    colors = turboOrParula(256);
    indices = max(1, min(256, round(heat*255)+1));
    heatRgb = reshape(colors(indices(:),:), [size(heat), 3]);
    surface(ax, worldX, worldY, ones(size(worldX))*0.1, heatRgb, ...
        "FaceColor", "texturemap", "EdgeColor", "none", ...
        "AlphaData", heat*0.75, "FaceAlpha", "texturemap", "AlphaDataMapping", "none");
    view(ax, 2);
end


function colors = turboOrParula(count)
    if exist('turbo', 'file') || exist('turbo', 'builtin')
        colors = turbo(count);
    else
        colors = parula(count);
    end
end


function xyz = readPlyXyz(path)
    fid = fopen(path, "r", "ieee-le");
    if fid < 0
        error("PAP:PLY", "No se pudo abrir %s", path);
    end
    closer = onCleanup(@()fclose(fid)); %#ok<NASGU>
    if ~strcmp(strtrim(fgetl(fid)), 'ply')
        error("PAP:PLY", "El archivo no es PLY.");
    end
    format = ""; vertexCount = 0; properties = strings(0);
    while true
        line = string(strtrim(fgetl(fid)));
        if startsWith(line, "format ")
            pieces = split(line); format = pieces(2);
        elseif startsWith(line, "element vertex ")
            pieces = split(line); vertexCount = str2double(pieces(end));
        elseif startsWith(line, "property ")
            pieces = split(line); properties(end+1) = pieces(end); %#ok<AGROW>
        elseif line == "end_header"
            break
        elseif strlength(line) == 0
            error("PAP:PLY", "Cabecera PLY incompleta.");
        end
    end
    if vertexCount < 1 || numel(properties) < 3 || ~all(properties(1:3) == ["x","y","z"])
        error("PAP:PLY", "Se esperaba una nube PLY con propiedades x, y, z.");
    end
    if format == "binary_little_endian"
        if numel(properties) ~= 3
            error("PAP:PLY", "El lector base admite PLY binario XYZ; use pcread para campos adicionales.");
        end
        data = fread(fid, [3 vertexCount], "single=>double");
        xyz = data.';
    elseif format == "ascii"
        data = textscan(fid, "%f %f %f", vertexCount, "CollectOutput", true);
        xyz = data{1};
    else
        error("PAP:PLY", "Formato PLY no compatible: %s", format);
    end
end


function metrics = calculateMetrics(gridImage, config, trajectory, coverage, detections, pointCount)
    known = ~(gridImage >= 180 & gridImage <= 225);
    metrics = struct();
    metrics.resolution_m = config.resolution;
    metrics.known_percent = 100*nnz(known)/numel(known);
    metrics.known_area_m2 = nnz(known)*config.resolution^2;
    metrics.path_length_m = 0;
    if ~isempty(trajectory) && all(ismember({'x_m','y_m'}, trajectory.Properties.VariableNames))
        metrics.path_length_m = sum(hypot(diff(trajectory.x_m), diff(trajectory.y_m)));
    end
    metrics.camera_samples = height(coverage);
    metrics.detections = height(detections);
    metrics.point_count_3d = pointCount;
end


function drawSummary(ax, metrics, metadata)
    lines = [
        "RESUMEN CUANTITATIVO"
        ""
        sprintf("Resolucion: %.3f m/celda", metrics.resolution_m)
        sprintf("Area observada: %.1f %%", metrics.known_percent)
        sprintf("Area conocida aproximada: %.2f m^2", metrics.known_area_m2)
        sprintf("Longitud de trayectoria: %.2f m", metrics.path_length_m)
        sprintf("Muestras RGB-D: %d", metrics.camera_samples)
        sprintf("Detecciones semanticas: %d", metrics.detections)
        sprintf("Puntos en nube 3D: %s", formatInteger(metrics.point_count_3d))
    ];
    if isfield(metadata, 'schema')
        lines(end+1) = "";
        lines(end+1) = "Formato: " + string(metadata.schema);
    end
    text(ax, 0.03, 0.95, lines, "Units", "normalized", ...
        "VerticalAlignment", "top", "FontName", "Courier", "FontSize", 11);
end


function value = formatInteger(number)
    value = sprintf('%.0f', round(number));
end


function [folder, baseName] = outputLocation(inputPath, extractedFolder, yamlFile)
    if isfile(inputPath)
        [folder, baseName] = fileparts(inputPath);
    else
        folder = extractedFolder;
        [~, baseName] = fileparts(yamlFile);
    end
    baseName = string(baseName);
end
