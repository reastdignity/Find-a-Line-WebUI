# Getting started with Find-a-Line

Find-a-Line reads elevation data and shows you where a highline could go: two anchors on steep ground, with enough air under the webbing. You point at a place on a map, wait a few minutes, and get a map of possible lines with their length, height and clearance.

![A result: the spots on the map, the values of one line and its terrain profile](docs/images/start-result.jpg)

There are two ways to use it:

- **On the website.** Nothing to install. The site may limit how large a search can be and how many you run in a day.
- **On your own computer.** About 15 minutes to set up, once. No limits after that.

Start with the website. If you like what you see, set it up on your own computer later: it looks and works the same there.

## 1. Open the website

1. Go to [findaline.lukawski.org](https://findaline.lukawski.org).
2. Sign in with GitHub or Google. The site keeps your user id and display name from them, no e-mail address.

You land on *Home*. It is empty for now; later your searches live here.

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

You are back on *Home*, and your search is a card that shows its progress. A small search takes a few minutes. When it is done, click the card.

One thing to check before you start: the bar at the bottom names the data the search will use. A **1 m grid** is detailed data, good for lines of any length. A **30 m grid** means the place has only coarse data, and only long lines (about 100 m and more) can be found. The [coverage map](https://findaline.lukawski.org/coverage) shows which countries have which.

## 3. Reading the result

That is the picture at the top of this page. What you are looking at:

- **The tags B1, B2 and so on are spots.** Many found lines are almost the same, with anchors a few metres apart, so they are put together into one spot. The list on the left holds the same spots.
- **Pink lines** are clear of the ground. **Orange lines** are clear of the ground, but not of trees or buildings.
- **Click a line** (or its row in the list) to see its length, mean height, clearance and both anchors on the right.
- **The profile** at the bottom is the line seen from the side: the ground, the webbing and how far it sags with an athlete on it.
- **3D view** shows the line in the terrain. The layers button in the map's top-right corner switches to **Orthophoto**, aerial photos you can zoom into to check the rock and the trees.
- **Too many lines?** The chips *Length*, *Clearance* and *Height* hide the ones you do not want. They hide lines only; they never start a new search.
- **The star** keeps a line in your *Favourites*.

On a phone the list is a sheet at the bottom of the map: slide it up.

**Then go and look.** The result comes from terrain data. It does not see loose rock, small trees or new buildings, and it does not check a fall onto the backup. Check every line on the spot before you rig it.

## 4. Running it on your own computer

You need Windows, macOS or Linux, an internet connection and about 1 GB of free disk space. You will paste one or two commands into a terminal; that is all the typing there is.

### Install uv

uv is a small tool that fetches Python and everything else Find-a-Line needs. You do not install Python yourself.

- **Windows:** press the Windows key, type `powershell`, press Enter. Paste this line and press Enter:

  ```
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```

- **macOS:** press Command+Space, type `terminal`, press Enter. **Linux:** open a terminal. Paste this line and press Enter:

  ```
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

Then close that window.

### Get Find-a-Line

Pick one.

**A ZIP file**, if you just want to try it:

1. Open [the project's page on GitHub](https://github.com/reastdignity/Find-a-Line-WebUI), press the green **Code** button, then **Download ZIP**.
2. Unpack it somewhere you will find it again. On Windows: right-click the file and choose *Extract All*. Looking into the ZIP is not enough, it has to be unpacked.

**Git**, if you want to get new versions with one command later:

```
git clone https://github.com/reastdignity/Find-a-Line-WebUI.git
```

This makes a `Find-a-Line-WebUI` folder in your user folder. No Git yet? On Windows get it from [git-scm.com](https://git-scm.com/downloads/win); on macOS run `xcode-select --install`; on Linux it is in your package manager.

### Start it

Open the folder and:

- **Windows:** double-click `start.bat`. If Windows asks whether to run it, say yes.
- **macOS:** double-click `start.command`. The first time, right-click it and choose *Open* instead.
- **Linux:** open a terminal in the folder and run `./start.sh`.

The first start takes a few minutes, with a lot of text scrolling by: uv is downloading Python and the libraries. Then your browser opens Find-a-Line on *Home*, with no sign-in. From here on it is step 2 above.

The window that opened with it is Find-a-Line itself. Keep it open while you work, and close it to stop.

Searches are slower to begin with than on the website: the first one in a new place downloads its elevation data and aerial photos, which can take 10 to 20 minutes. The data are kept, so the next search nearby is much faster.

### Next time, and new versions

Next time just start it the same way: `start.bat`, `start.command` or `./start.sh`.

For a new version, close Find-a-Line first. Then:

- **With Git:** open a terminal, then `cd Find-a-Line-WebUI` and `git pull`.
- **With a ZIP:** download and unpack the new ZIP. Move the folders `cache`, `runs` and `work` and the file `jobs.sqlite` from the old folder into the new one. They hold your data and your searches.

## If something goes wrong

- **"uv is not recognised" or "command not found".** Close every terminal window and start again. Still the same? Run the install line once more.
- **macOS will not open `start.command`.** Open the Terminal, type `cd ` (with the space), drag the Find-a-Line folder into the window, press Enter. Then run `chmod +x start.command` and try again.
- **The search takes forever.** Cancel it from the ⋯ menu on its card and start a smaller one: a shorter radius does the most.
- **No lines found.** Try a larger radius. If the bar said 30 m grid, choose **Long and exposed**: short lines cannot be found there.
- **A download failed.** The data servers are busy now and then. Choose *Edit & run again* in the card's ⋯ menu; what was already downloaded is kept.
- **The disk is full** (your own computer). Delete folders inside `cache`. Whatever a search needs is downloaded again.

## Want more?

All of it is in the [README](README.md):

- [Every button of the app](README.md#in-the-browser), and the other four goals of a search
- [Which countries have detailed data](README.md#data-sources), how to refresh downloaded data and how to use your own elevation file
- [A worked example](README.md#examples) at Żabi Koń, with pictures
- [The command line](README.md#getting-started) and [all its options](README.md#options), for searching without the browser
- [OpenStreetMap extracts](README.md#openstreetmap-extracts), if searches near a coast often warn about the coastline
