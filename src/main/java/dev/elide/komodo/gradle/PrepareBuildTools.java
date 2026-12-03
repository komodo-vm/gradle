package dev.elide.komodo.gradle;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.DigestOutputStream;
import java.util.HexFormat;
import java.util.zip.*;
import org.gradle.api.DefaultTask;
import org.gradle.api.GradleException;
import org.gradle.api.file.ConfigurableFileCollection;
import org.gradle.api.file.DirectoryProperty;
import org.gradle.api.provider.Property;
import org.gradle.api.tasks.*;
import org.gradle.work.DisableCachingByDefault;

@DisableCachingByDefault(because = "Contains the local Komodo installation path")
public abstract class PrepareBuildTools extends DefaultTask {
    private static final String SPI = "META-INF/services/org.jetbrains.kotlin.buildtools.api.KotlinToolchains";
    @Classpath public abstract ConfigurableFileCollection getImplementationJar();
    @Input public abstract Property<String> getCompilerHome();
    @Input public abstract Property<String> getFallback();
    @OutputDirectory public abstract DirectoryProperty getOutputDirectory();

    @TaskAction public void prepare() throws IOException, NoSuchAlgorithmException {
        File impl = getImplementationJar().getSingleFile();
        if (!impl.getName().equals("kotlin-build-tools-impl-2.4.20.jar")) {
            throw new GradleException("Komodo's CLI adapter requires kotlin-build-tools-impl 2.4.20, got " + impl);
        }
        String fallback = getFallback().get();
        if (!fallback.equals("true") && !fallback.equals("false")) {
            throw new GradleException("komodo.compatibilityFallback must be true or false");
        }
        Path directory = getOutputDirectory().get().getAsFile().toPath();
        Path temporary = Files.createTempFile(getTemporaryDir().toPath(), "adapter-", ".jar");
        var digest = MessageDigest.getInstance("SHA-256");
        try (var out = new ZipOutputStream(new DigestOutputStream(Files.newOutputStream(temporary), digest));
             var stock = new ZipInputStream(Files.newInputStream(impl.toPath()));
             var adapter = new ZipInputStream(PrepareBuildTools.class.getResourceAsStream("/komodo-bta.jar"))) {
            copy(stock, out);
            copy(adapter, out);
            entry(out, SPI);
            out.write("dev.elide.komodo.bta.KomodoToolchains\n".getBytes(StandardCharsets.UTF_8));
            entry(out, "komodo/compiler-settings");
            var settings = new DataOutputStream(out);
            settings.writeUTF(getCompilerHome().get());
            settings.writeBoolean(Boolean.parseBoolean(fallback));
        }
        // KGP and URLClassLoader keep jar handles. Never overwrite an open jar in place.
        Path output = directory.resolve("build-tools-" + HexFormat.of().formatHex(digest.digest()) + ".jar");
        Files.move(temporary, output, StandardCopyOption.REPLACE_EXISTING);
        try (var files = Files.newDirectoryStream(directory, "build-tools-*.jar")) {
            for (Path file : files) if (!file.equals(output)) Files.delete(file);
        }
    }

    private static void copy(ZipInputStream source, ZipOutputStream out) throws IOException {
        ZipEntry item;
        while ((item = source.getNextEntry()) != null) {
            if (item.isDirectory() || item.getName().equals(SPI) || item.getName().equals("META-INF/MANIFEST.MF")) continue;
            entry(out, item.getName());
            source.transferTo(out);
        }
    }

    private static void entry(ZipOutputStream out, String name) throws IOException {
        var item = new ZipEntry(name);
        item.setTime(0);
        out.putNextEntry(item);
    }
}
