# Getting started with Find-a-Line

You know the feeling: a valley, two rock faces, and the question whether a line would go between them. Find-a-Line answers that from elevation data. It puts anchors on steep ground, checks every pair for enough air under the webbing, and draws what is left on a map.

![A result: the spots on the map, the values of one line and its terrain profile](docs/images/start-result.jpg)

There are two ways to use it:

| Where | What it takes |
| --- | --- |
| On the website | Nothing to install. The site may limit how large a search can be and how many you run in a day. |
| On your own computer | About 15 minutes to set up, once. No limits after that. |

We start with the website. If you like what you see, set it up on your own computer later: it looks and works the same there.

## 1. Open the website

1. Go to [findaline.lukawski.org](https://findaline.lukawski.org).
2. Sign in with GitHub or Google. The sign-in page says what that means: "The site keeps your provider's user id and display name, no e-mail address."

You land on *Home*. Your searches will live here, as cards like the one in the picture.

![Home, with the New search button and one finished search](docs/images/start-home.png)

If the page says your account is waiting for approval, an administrator has to let you in first. Come back a bit later.

## 2. Your first search

For the first try, pick a crag you already know. You will see at once what the map gets right and what it misses.

1. Press **New search**.
2. Under *What are you looking for?* leave **The best lines here**. The other choices can wait.
3. Find your place: type its name into *Go to a place* and press Enter, or just drag and zoom the map.
4. Click the map in the middle of the area you care about. A circle appears: that is what gets searched. The *Search radius* slider makes it bigger or smaller. Small is fine for a start.
5. Press **Start search**.

![The search page: the goals on the left, the circle on the map, Start search at the bottom right](docs/images/start-search.jpg)

You are back on *Home*, and your search is a card that shows its progress. The first search in a new place is the slow one, because its elevation data has to be downloaded first. When it is done, click the card.

One thing to check before you start: the bar at the bottom names the data the search will use. A **1 m grid** is detailed data, good for lines of any length. A **30 m grid** means the place has only coarse data, and only long lines (about 100 m and more) can be found. The [coverage map](https://findaline.lukawski.org/coverage) shows which countries have which.

## 3. Reading the result

That is the picture at the top of this page.

The tags B1, B2 and so on are *spots*. Many found lines are almost the same, with anchors a few metres apart, so they are put together into one spot. The list on the left holds the same spots. Pink lines are clear of the ground, and of trees and buildings where the place has data on them; orange lines are clear of the ground, but not of trees or buildings.

Click a line, or its row in the list. On the right you get its length, mean height, clearance (the air left under the webbing where it comes closest to the ground) and both anchors. At the bottom is its profile, the line seen from the side: the ground, the webbing, and how far it sags with an athlete on it.

A few things worth trying:

- *3D view* shows the line in the terrain.
- The layers button in the map's top-right corner switches the background to aerial photos, where the place has them. Zoom in to check the rock and the trees.
- Too many lines? The chips *Length*, *Clearance* and *Height* hide the ones you do not want. They never start a new search.
- The star keeps a line in your *Favourites*.
- On a phone the list is a sheet at the bottom of the map: slide it up.

Then go and look. The app says it best itself:

> The result comes from terrain data. It does not see loose rock, small trees or new buildings, and it does not check a fall onto the backup. Check every line before you rig it.

## 4. Running it on your own computer

You need Windows, macOS or Linux, an internet connection and about 1 GB of free disk space. You will paste one or two commands into a terminal; that is all the typing there is.

### Install uv

uv is a small tool that fetches Python and everything else Find-a-Line needs. You do not install Python yourself.

On **Windows**, press the Windows key, type `powershell` and press Enter. Paste this line and press Enter:

```
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

On **macOS**, press Command+Space, type `terminal` and press Enter. On **Linux**, open a terminal. Paste this line and press Enter:

```
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then close that window.

### Get Find-a-Line

Pick one of the two.

**A ZIP file**, if you just want to try it:

1. Open [the project's page on GitHub](https://github.com/reastdignity/Find-a-Line-WebUI), press the green **Code** button, then **Download ZIP**.
2. Unpack it somewhere you will find it again. On Windows: right-click the file and choose *Extract All*. Looking into the ZIP is not enough, it has to be unpacked. The files may sit one folder deeper than you expect: open folders until you see `start.bat`.

**Git**, if you want to get new versions with one command later:

1. Install Git. Windows: from [git-scm.com](https://git-scm.com/downloads/win), the default options are fine. macOS: run `xcode-select --install` in the Terminal. Linux: it is in your package manager.
2. Open a new PowerShell or terminal window and run:

   ```
   git clone https://github.com/reastdignity/Find-a-Line-WebUI.git
   ```

   This makes a `Find-a-Line-WebUI` folder in your user folder.

### Start it

Open the folder and:

| System | How to start |
| --- | --- |
| Windows | Double-click `start.bat`. If Windows warns about a file from the internet, let it run: *Run*, or *More info* and then *Run anyway*. |
| macOS | Double-click `start.command`. The first time, right-click it and choose *Open* instead. |
| Linux | Open a terminal in the folder and run `./start.sh`. |

The first start takes a few minutes, with a lot of text scrolling by: uv is downloading Python and the libraries. Then your browser opens Find-a-Line on *Home*, with no sign-in. From here on it is step 2 above.

The window that opened with it is Find-a-Line itself. Keep it open while you work, and close it to stop.

Everything a search downloads is kept on your disk, so the second search in the same area is much faster than the first.

### Next time, and new versions

Next time just start it the same way.

For a new version, close Find-a-Line first. Then:

| You got it with | Do this |
| --- | --- |
| Git | Open a terminal, then `cd Find-a-Line-WebUI` and `git pull`. |
| A ZIP | Download and unpack the new ZIP. Move the folders `cache`, `runs` and `work` (and `countries`, if there is one) and every file whose name starts with `jobs.sqlite` from the old folder into the new one. They hold your data, your searches and your favourites. |

## If something goes wrong

| What you see | What to do |
| --- | --- |
| "uv is not recognised" or "command not found" | Close every terminal window and start again. Still the same? Run the install line once more. |
| macOS will not open `start.command` | Open the Terminal, type `cd ` (with the space), drag the Find-a-Line folder into the window and press Enter. Then run `sh start.command`. |
| Linux says "Permission denied" for `./start.sh` | Run `sh start.sh` instead. |
| The search takes forever | Cancel it from the ⋯ menu on its card and start a smaller one. A shorter radius does the most. |
| No lines found | Try a larger radius. If the bar said 30 m grid, choose *Long and exposed*: short lines cannot be found there. |
| A download failed | The data servers are busy now and then. Choose *Edit & run again* in the card's ⋯ menu; what was already downloaded is kept. |
| The disk is full (your own computer) | Delete folders inside `cache`. Whatever a search needs is downloaded again. |

## Want more?

The reference lives in `docs/`:

- [Every part of the app](docs/using-the-app.md): the search page, the result, the 3D view
- [Which countries have detailed data](docs/data.md), how to refresh downloaded data and how to use your own elevation file
- [A worked example](docs/examples.md) at Żabi Koń, with pictures
- [The command line](docs/command-line.md) and [all its options](docs/command-line.md#options), for searching without the browser
- [OpenStreetMap extracts](docs/data.md#openstreetmap-extracts), if searches near a coast often warn about the coastline
