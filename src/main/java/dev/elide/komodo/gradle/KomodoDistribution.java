package dev.elide.komodo.gradle;

import java.io.File;
import java.util.List;
import java.util.Locale;
import org.gradle.api.GradleException;
import org.gradle.api.Project;
import org.gradle.api.provider.Provider;
import org.gradle.api.tasks.TaskProvider;

final class KomodoDistribution {
    final Provider<File> home;
    final TaskProvider<KomodoAccessTask> install;

    KomodoDistribution(Project project) {
        var props = project.getProviders();
        var projectDir = project.getLayout().getProjectDirectory();
        var version = props.gradleProperty("komodo.version").orElse("").map(value -> {
            if (!value.matches("[0-9][0-9A-Za-z.-]*")) throw new GradleException("Set komodo.version to a release version");
            return value;
        });
        var platform = props.systemProperty("os.name").zip(props.systemProperty("os.arch"), KomodoDistribution::platform);
        var digest = platform.flatMap(key -> props.gradleProperty("komodo.sha256." + key).orElse("").map(value -> {
            if (!value.matches("[0-9a-f]{64}")) {
                throw new GradleException("Set komodo.sha256." + key + " to the lowercase release checksum");
            }
            return value;
        }));
        File cache = new File(project.getGradle().getGradleUserHomeDir(), "caches/komodo/distributions");
        var root = version.zip(platform, (v, p) -> "komodo-" + v + "-" +
                p.replace("x86_64", "amd64").replace("aarch64", "arm64").replace('_', '-'));
        home = root.zip(digest, (directory, sha) -> new File(new File(cache, sha), directory));
        var archive = platform.flatMap(key -> props.gradleProperty("komodo.archive." + key)).map(path -> projectDir.file(path).getAsFile());
        boolean offline = project.getGradle().getStartParameter().isOffline();
        project.getTasks().register("komodoLogin", KomodoAccessTask.class, task -> {
            task.setGroup("Komodo");
            task.setDescription("Authorize this user to download licensed Komodo releases.");
            task.getArguments().set(List.of("login"));
        });
        install = project.getTasks().register("installKomodo", KomodoAccessTask.class, task -> {
            task.setGroup("Komodo");
            task.setDescription("Install the pinned Komodo distribution for this host.");
            var args = task.getArguments();
            args.addAll("install", "--cache", cache.getAbsolutePath(), "--version");
            args.add(version);
            args.add("--platform");
            args.add(platform);
            args.add("--sha256");
            args.add(digest);
            args.addAll(archive.map(file -> List.of("--archive", file.getAbsolutePath())).orElse(List.of()));
            if (offline) args.add("--offline");
        });
    }

    private static String platform(String os, String arch) {
        String family = os.toLowerCase(Locale.ROOT);
        String cpu = switch (arch.toLowerCase(Locale.ROOT)) {
            case "x86_64", "amd64" -> "x86_64";
            case "aarch64", "arm64" -> "aarch64";
            default -> throw new GradleException("Unsupported Komodo release architecture: " + arch);
        };
        if (family.equals("linux")) return "linux_" + cpu;
        if (family.startsWith("mac") || family.equals("darwin")) return "macos_" + cpu;
        throw new GradleException("Unsupported Komodo release operating system: " + os);
    }
}
