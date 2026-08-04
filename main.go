package main

import (
	"bytes"
	"crypto/md5"
	"errors"
	"fmt"
	"hash"
	"io/fs"
	"os"
)

type File struct {
	src  string
	dest string
}

func digest(f fs.FS, h hash.Hash, path string) ([]byte, error) {
	if !fs.ValidPath(path) {
		return nil, errors.New("Invalid path: " + path)
	}
	raw, err := fs.ReadFile(f, path)
	if err != nil {
		return nil, err
	}
	h.Write(raw)
	digest := h.Sum(nil)
	h.Reset()
	return digest, nil
}

var configs = [...]*File{
	{src: "foo.txt", dest: "bar.txt"},
}

// TODO: read from local directory and map to ~
func main() {
	filesystem := os.DirFS(".")
	hash := md5.New()

	for _, config := range configs {
		srcDigest, err := digest(filesystem, hash, config.src)
		if err != nil {
			fmt.Println(err)
			continue
		}
		destDigest, err := digest(filesystem, hash, config.dest)
		if err != nil {
			fmt.Println(err)
			continue
		}
		if bytes.Equal(srcDigest, destDigest) {
			fmt.Println("'" + config.src + "' digest is equivalent to '" + config.dest + "' digest, skipping.")
			continue
		}
		fmt.Println("Should write '" + config.src + "' to '" + config.dest + "'.")
	}
}
