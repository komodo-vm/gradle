package dev.elide.komodo.bta;

import java.io.*;
import java.nio.file.*;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Pattern;
import java.util.zip.ZipFile;
import org.jetbrains.kotlin.buildtools.api.*;
import org.jetbrains.kotlin.buildtools.api.jvm.operations.JvmCompilationOperation;

final class CliCompilation {
    private final Path home;
    private final JvmCompilationOperation operation;
    String module;
    private String target;
    private String classpath;
    private String jdk;
    private Path stdlib;

    CliCompilation(Path home, JvmCompilationOperation operation) {
        this.home = home;
        this.operation = operation;
    }

    String unsupported(ExecutionPolicy policy) {
        if (!(policy instanceof ExecutionPolicy.InProcess)) return "daemon execution requested";
        if (operation.get(JvmCompilationOperation.INCREMENTAL_COMPILATION) != null) return "incremental compilation requested";
        if (Boolean.TRUE.equals(operation.get(BaseCompilationOperation.GENERATE_COMPILER_REF_INDEX))) return "compiler reference index requested";
        if (operation.get(BaseCompilationOperation.LOOKUP_TRACKER) != null) return "lookup tracking requested";
        if (operation.getSources().isEmpty()) return "empty source list";
        if (operation.getSources().stream().anyMatch(path -> !path.toString().endsWith(".kt"))) return "non-Kotlin or script sources";
        var args = operation.getCompilerArguments().toArgumentStrings();
        if (!args.contains("-no-stdlib") || !args.contains("-no-reflect")) {
            return "implicit Kotlin home library lookup requested";
        }
        for (int i = 0; i < args.size(); i++) {
            String arg = args.get(i);
            switch (arg) {
                case "-module-name" -> module = args.get(++i);
                case "-jvm-target" -> target = args.get(++i);
                case "-classpath" -> classpath = args.get(++i);
                case "-jdk-home" -> jdk = args.get(++i);
                case "-Xallow-no-source-files", "-no-stdlib", "-no-reflect" -> { /* Dependencies are supplied on the classpath. */ }
                default -> {
                    if (arg.startsWith("-Xplugin=")) return "compiler plugins requested (-Xplugin)";
                    return "unsupported compiler argument " + arg.split("=", 2)[0];
                }
            }
        }
        if (module == null || !module.matches("[A-Za-z_][A-Za-z0-9_-]*")) {
            return "Komodo requires a module name matching [A-Za-z_][A-Za-z0-9_-]*, got " + module;
        }
        if (target == null) return "an explicit JVM target is required";
        if (jdk == null) return "a JDK home is required";
        if (classpath != null) {
            for (String file : classpath.split(Pattern.quote(File.pathSeparator))) {
                var library = Path.of(file);
                if (library.getFileName().toString().matches("kotlin-stdlib(-[0-9][^/]*)?\\.jar")
                        && Files.isRegularFile(library)) {
                    stdlib = library;
                    break;
                }
            }
        }
        if (stdlib == null) return "the declared classpath must include a kotlin-stdlib jar";
        return null;
    }

    CompilationResult run(KotlinLogger logger) {
        Path dest = operation.getDestinationDirectory().toAbsolutePath();
        try {
            Files.createDirectories(dest.getParent());
            Path jar = Files.createTempFile(dest.getParent(), ".komodo-", ".jar");
            try {
                var command = new ArrayList<>(List.of(home.resolve("komodoc").toString()));
                command.add("-Dkotlin.jdkHome=" + jdk);
                command.add("-Dkotlin.stdlibJar=" + stdlib);
                command.addAll(List.of("compile", module));
                operation.getSources().forEach(path -> command.add(path.toString()));
                command.addAll(List.of("--emit", "jvm", "--jvm-target", target));
                command.addAll(List.of("--classpath", classpath));
                command.addAll(List.of("-o", jar.toString()));
                var builder = new ProcessBuilder(command);
                builder.environment().put("JAVA_HOME", jdk);
                if (execute(builder, logger) != 0) return CompilationResult.COMPILATION_ERROR;
                extractClasses(jar, dest);
                return CompilationResult.COMPILATION_SUCCESS;
            } finally {
                Files.deleteIfExists(jar);
            }
        } catch (IOException e) {
            throw new UncheckedIOException("Komodo compilation failed", e);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Komodo compilation interrupted", e);
        }
    }

    private static int execute(ProcessBuilder builder, KotlinLogger logger) throws IOException, InterruptedException {
        // Keep waitFor interruptible and keep diagnostics on the Gradle task that launched the child.
        Path messages = Files.createTempFile("komodoc-", ".log");
        try {
            var process = builder.redirectErrorStream(true).redirectOutput(messages.toFile()).start();
            int status;
            try {
                status = process.waitFor();
            } finally {
                if (process.isAlive()) process.destroyForcibly();
            }
            try (var lines = Files.newBufferedReader(messages)) {
                String line;
                while ((line = lines.readLine()) != null) {
                    if (logger == null) System.err.println(line);
                    else if (status == 0) logger.lifecycle(line);
                    else logger.error(line, null);
                }
            }
            return status;
        } finally {
            Files.deleteIfExists(messages);
        }
    }

    private static void extractClasses(Path jar, Path dest) throws IOException {
        try (var zip = new ZipFile(jar.toFile())) {
            var entries = zip.entries();
            while (entries.hasMoreElements()) {
                var entry = entries.nextElement();
                if (entry.isDirectory() || entry.getName().equalsIgnoreCase("META-INF/MANIFEST.MF")) continue;
                Path path = dest.resolve(entry.getName()).normalize();
                if (!path.startsWith(dest)) throw new IOException("Invalid compiler output entry " + entry.getName());
                Files.createDirectories(path.getParent());
                try (var input = zip.getInputStream(entry)) {
                    Files.copy(input, path, StandardCopyOption.REPLACE_EXISTING);
                }
            }
        }
    }
}
